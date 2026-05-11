"""
Unified document ingestion pipeline (FINAL MERGED VERSION)
----------------------------------------------------------
Priority: YOUR pipeline and behaviour, plus safe merges from dev.

Includes:
✅ PDF/HTML/Markdown/TXT ingestion with robust fallbacks
✅ Persistent dedup via content-hash registry
✅ YAML front matter (Markdown)
✅ Source type normalization: {"hospital","national","state"} only
✅ Page-range + section (heading) meta per chunk
✅ Index term extraction (NLTK fallback to regex)
✅ Advisory lock on upsert (race-safe)
✅ Dev merges:
   - Tenants table auto-insert for hospital docs
   - Discover markdown in resources/tenants and resources/national
   - S3 URL auto-mapping from repo paths (resources/* → s3://…)
"""

import os
import sys
import csv
import uuid
import json
import re
import logging
import hashlib
import subprocess
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple, TypedDict
from urllib.parse import urlparse
from dotenv import load_dotenv

# ---- bootstrap path/env
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
load_dotenv()

# ---- logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("data/log_files/ingestion.log", mode="a", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)
for name in ("pdfminer", "pdfminer.pdfinterp", "pdfminer.cmapdb"):
    logging.getLogger(name).setLevel(logging.ERROR)

# ---- deps
try:
    import pdfplumber
    import psycopg
    from psycopg.types.json import Json
    from pgvector.psycopg import register_vector
    from bs4 import BeautifulSoup
    from bs4.element import Tag
    from src.solara_ds.chunking_semantic import chunk_text_semantic_preset_medium
    from src.solara_ds.embeddings import embed_texts
    from scripts.ensure_schema import ensure_schema
    from src.solara_ds.db_guard import get_db_url
    from scripts.utils import (
        safe_filename,
        parse_simple_date,
        validate_file_path,
    )
    from src.solara_ds.text_clean import (
        sanitize_for_db,
        finalize_for_db,
        clean_text,
        clean_markdown_for_db,
        clean_heading_text,
        filter_heading_spacy,
        PAGEONLY_NUMBER as _PAGEONLY_NUMBER,  # use centralized pattern
        STOPWORDS_EN,
    )
    from src.solara_ds.text_clean import (
        sanitize_for_db,
        finalize_for_db,
        clean_heading_text,
        filter_heading_spacy,
        clean_text,
        PAGEONLY_NUMBER as _PAGEONLY_NUMBER,
        STOPWORDS_EN,
    )
    from src.solara_ds.mime import is_pdf_file
except ImportError as e:
    print(f"Missing dependency: {e}")
    print("Install with: pip install pdfplumber psycopg[binary] beautifulsoup4 lxml llama-index-core")
    sys.exit(1)

# Optional libs
try:
    from pdfminer.high_level import extract_text as pdfminer_extract_text  # type: ignore
except Exception:
    pdfminer_extract_text = None
try:
    import yaml
except Exception:
    yaml = None

try:
    from ftfy import fix_text as _fix_text
except Exception:
    def _fix_text(s: str) -> str:
        return s


# =========================
# Dedup registry (content-hash on CLEANED text)
# =========================
REGISTRY_PATH = Path("data/ingested_hashes.json")

def load_hash_registry() -> Dict[str, Any]:
    if REGISTRY_PATH.exists():
        try:
            data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
            return {"hashes": set(data.get("hashes", [])),
                    "paths": data.get("paths", {})}
        except Exception:
            return {"hashes": set(), "paths": {}}
    return {"hashes": set(), "paths": {}}

def save_hash_registry(reg: Dict[str, Any]) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(
        json.dumps({"hashes": sorted(list(reg["hashes"])),
                    "paths": reg["paths"]}, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

def sha256_of_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# =========================
# Metadata loader (JSON preferred; CSV fallback)
# =========================
def load_metadata_map(
    path_csv: str = "data/metadata.csv",
    path_json: str = "data/resources_metadata.json",
) -> Dict[str, Dict[str, Any]]:
    m: Dict[str, Dict[str, Any]] = {}
    pjson = Path(path_json)
    if pjson.exists():
        try:
            data = json.loads(pjson.read_text(encoding="utf-8"))
            for row in data:
                doc_id = (row.get("doc_id") or "").strip()
                if doc_id:
                    m[doc_id] = row
            logger.info(f"Loaded metadata for {len(m)} documents from JSON")
            return m
        except Exception as e:
            logger.error(f"Failed to load metadata JSON: {e}")
    pcsv = Path(path_csv)
    if pcsv.exists():
        try:
            with pcsv.open(newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    doc_id = (row.get("doc_id") or "").strip()
                    if doc_id:
                        m[doc_id] = row
            logger.info(f"Loaded metadata for {len(m)} documents from CSV")
        except Exception as e:
            logger.error(f"Failed to read metadata CSV: {e}")
    return m


# =========================
# Source type normalization (3-class only)
# =========================
STATE_TOKENS = {"nsw", "vic", "qld", "sa", "wa", "tas", "act", "nt"}

def _domain(u: str) -> str:
    try:
        return urlparse(u).netloc.lower()
    except Exception:
        return ""

def _contains_state_token(s: str) -> bool:
    s = s.lower()
    return any(tok in s for tok in STATE_TOKENS)

def normalize_source_type(src_type, urls, source_name, text):
    # 0) Explicit valid
    if src_type in {"hospital", "national", "state"}:
        return src_type

    # 1) URL domain rules
    for u in urls:
        d = _domain(u)
        if not d:
            continue

        hospital_domains_env = os.getenv("HOSPITAL_DOMAINS", "")
        hospital_domains = {
            x.strip().lower() for x in hospital_domains_env.split(",") if x.strip()
        } | {
            "petermac.org",
            "svha.org.au",
            "svhm.org.au",
            "svph.org.au",
            "alfredhealth.org.au",
            "barwonhealth.org.au",
            "rbwhfoundation.com.au",
            "sah.org.au",
            "ramsayhealth.com.au",
        }
        if any(hd in d for hd in hospital_domains):
            return "hospital"

        if d.endswith(
            (
                "cancer.org.au",
                "canceraustralia.gov.au",
                "cancercouncil.com.au",
                "rarecancers.org.au",
                "myagedcare.gov.au",
            )
        ):
            return "national"

        if d.endswith(
            (
                "cancervic.org.au",
                "cancersa.org.au",
                "cancerwa.asn.au",
                "cancertas.org.au",
                "cancerqld.org.au",
                "canceract.org.au",
                "cancernt.org.au",
                "eviq.org.au",
                "health.nsw.gov.au",
                "health.vic.gov.au",
                "health.qld.gov.au",
                "health.wa.gov.au",
                "health.sa.gov.au",
                "health.tas.gov.au",
                "health.act.gov.au",
                "health.nt.gov.au",
            )
        ):
            return "state"

    # 1.5) Solara internal/local mirrors => treat as hospital
    if (source_name or "").lower().startswith("solara") or any(
        str(u).startswith("local://") for u in urls
    ):
        return "hospital"

    # 2) Source name heuristics
    sn = (source_name or "").lower()
    if "hospital" in sn or "health service" in sn or "health network" in sn:
        return "hospital"
    if any(
        x in sn
        for x in [
            "cancer council nsw",
            "cancer council vic",
            "cancer council queensland",
            "cancer council wa",
            "cancer council sa",
            "cancer council tas",
            "cancer council act",
            "cancer council nt",
        ]
    ):
        return "state"
    if "cancer council" in sn:
        return "national"

    # 3) Text heuristics
    t = (text or "").lower()[:1000]
    if "call cancer council 13 11 20" in t or "13 11 20" in t:
        return "national"
    if "cancer institute nsw" in t or _contains_state_token(t):
        return "state"

    # 4) Default
    return "national"


# =========================
# Readers & fallbacks
# =========================
def _pdftotext_available() -> bool:
    try:
        subprocess.run(["pdftotext", "-v"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        return True
    except Exception:
        return False

def _pdftotext_extract(file_path: str) -> str:
    try:
        tmp_out = Path(file_path).with_suffix(".pdftxt.tmp")
        res = subprocess.run(["pdftotext", "-layout", file_path, str(tmp_out)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
        if res.returncode != 0 and not tmp_out.exists():
            return ""
        text = tmp_out.read_text(encoding="utf-8", errors="ignore") if tmp_out.exists() else ""
        try:
            if tmp_out.exists():
                tmp_out.unlink(missing_ok=True)
        finally:
            return text
    except Exception:
        return ""

class PdfDiag(TypedDict):
    page_count: int
    pages_with_words: int
    pages_with_images: int
    sample: list[dict[str, int]]

def _pdf_page_diagnostics(pdf: Any) -> PdfDiag:
    pages = getattr(pdf, "pages", [])
    sample_list: list[dict[str, int]] = []
    diag: PdfDiag = {
        "page_count": len(pages),
        "pages_with_words": 0,
        "pages_with_images": 0,
        "sample": sample_list,
    }
    for i, page in enumerate(pages[:10]):
        try:
            words = page.extract_words() or []
        except Exception:
            words = []
        try:
            images = page.images or []
        except Exception:
            images = []
        if words:
            diag["pages_with_words"] += 1
        if images:
            diag["pages_with_images"] += 1
        if i < 3:
            sample_list.append({"page": i + 1, "words": len(words), "images": len(images)})
    return diag

def _extract_pdf_pages_with_headings(file_path: str) -> List[Dict[str, Any]]:
    """
    Returns: [{"page_num": int, "text": str, "headings": List[str]}]
    Headings heuristic: lines built from chars whose size >= 85th percentile on that page,
    filtered via clean_heading_text + filter_heading_spacy.
    """
    pages: List[Dict[str, Any]] = []
    with pdfplumber.open(file_path) as pdf:
        try:
            diag = _pdf_page_diagnostics(pdf)
            logger.info(
                f"PDF diag {Path(file_path).name}: pages={diag['page_count']}, "
                f"pages_with_words={diag['pages_with_words']}, pages_with_images={diag['pages_with_images']}, "
                f"sample={diag['sample']}"
            )
        except Exception:
            pass

        for i, page in enumerate(pdf.pages):
            page_text = ""
            try:
                page_text = page.extract_text() or ""
            except Exception as e:
                logger.warning(f"Error reading page {i+1}: {e}")
                page_text = ""

            headings: List[str] = []
            try:
                chars = page.chars or []
                sizes: List[float] = []
                for ch in chars:
                    v = ch.get("size", None)
                    if isinstance(v, (int, float)):
                        sizes.append(float(v))
                cutoff: Optional[float] = None
                if sizes:
                    sizes_sorted = sorted(sizes)
                    cutoff = sizes_sorted[int(0.85 * (len(sizes_sorted) - 1))]
                if cutoff is not None:
                    lines_map: Dict[int, List[str]] = {}
                    for ch in chars:
                        v = ch.get("size", None)
                        if not isinstance(v, (int, float)) or float(v) < float(cutoff):
                            continue
                        y_bucket = int(round(float(ch.get("top", 0)) or 0.0))
                        txt = ch.get("text") or ""
                        if txt:
                            lines_map.setdefault(y_bucket, []).append(txt)
                    for y, line_chars in sorted(lines_map.items(), key=lambda kv: kv[0]):
                        line_text = "".join(line_chars).strip()
                        if not line_text:
                            continue
                        if len(line_text) <= 150 and not _PAGEONLY_NUMBER.match(line_text):
                            ht = clean_heading_text(line_text)
                            if ht and filter_heading_spacy(ht):
                                headings.append(ht)
                dedup: List[str] = []
                for h in headings:
                    if not dedup or (h != dedup[-1]):
                        dedup.append(h)
                headings = dedup[:5]
            except Exception:
                pass

            pages.append({"page_num": i + 1, "text": page_text, "headings": headings})
    return pages

def read_html(file_path: str) -> str:
    """
    Extract readable text from HTML.
    Keep <noscript> path because many Nitro/WordPress sites mirror content there.
    """
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        html_content = f.read()

    soup = BeautifulSoup(html_content, "lxml")

    # 1) Collect text from <noscript>
    noscript_text_parts: list[str] = []
    for ns in soup.find_all("noscript"):
        if isinstance(ns, Tag):
            inner_html = "".join(str(c) for c in ns.contents).strip()
            try:
                if inner_html:
                    ns_soup = BeautifulSoup(inner_html, "lxml")
                    noscript_text_parts.append(ns_soup.get_text("\n", strip=True))
                else:
                    noscript_text_parts.append(ns.get_text("\n", strip=True))
            except Exception:
                noscript_text_parts.append(ns.get_text("\n", strip=True))
        else:
            noscript_text_parts.append(str(ns).strip())

    noscript_text = "\n".join([t for t in noscript_text_parts if t]).strip()

    # 2) Remove only script/style/svg — keep noscript
    for tag in soup.find_all(["script", "style", "svg"]):
        tag.decompose()

    # 3) Remove site chrome
    for tag in soup.select(
        "header, nav, footer, aside, [role='navigation'], [role='banner'], [aria-label*='skip' i]"
    ):
        tag.decompose()

    # 4) Extract main text
    main_text = soup.get_text("\n", strip=True)

    # 5) Combine main + noscript
    def _substantive(s: str) -> bool:
        return len(s or "") >= 500

    if _substantive(noscript_text) and not _substantive(main_text):
        text = noscript_text
    elif noscript_text and noscript_text not in main_text:
        text = (main_text + "\n\n" + noscript_text).strip()
    else:
        text = main_text

    return text

def read_txt(path: str) -> str:
    return Path(path).read_text(encoding="utf-8", errors="ignore")

# --- Markdown with YAML front matter ---
def _split_front_matter(md: str) -> Tuple[Dict[str, Any], str]:
    m = re.match(r"^\s*---\s*\n(.*?)\n---\s*\n?(.*)$", md, re.DOTALL)
    if not m:
        return {}, md
    fm_raw, body = m.group(1), m.group(2)
    if yaml:
        try:
            fm = yaml.safe_load(fm_raw) or {}
        except Exception:
            fm = {}
    else:
        fm = {}
        for line in fm_raw.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                fm[k.strip()] = v.strip().strip('"').strip("'")
    return (fm if isinstance(fm, dict) else {}), body

def read_markdown_with_fm(path: str) -> Tuple[Dict[str, Any], str]:
    raw = Path(path).read_text(encoding="utf-8", errors="ignore")
    fm, body = _split_front_matter(raw)
    return fm, body


# =========================
# Index terms (NLTK with fallback)
# =========================
def _ensure_nltk():
    try:
        import nltk  # type: ignore
        resources = [
            ("tokenizers/punkt", "punkt"),
            ("corpora/stopwords", "stopwords"),
            ("taggers/averaged_perceptron_tagger", "averaged_perceptron_tagger"),
        ]
        for res_path, pkg in resources:
            try:
                nltk.data.find(res_path)  # type: ignore
            except LookupError:
                try:
                    nltk.download(pkg, quiet=True)  # type: ignore
                except Exception:
                    pass
        return nltk
    except Exception:
        return None

def _extract_index_terms(raw_text: str, headings: List[str], max_terms: int = 40) -> List[str]:
    import re
    from collections import Counter

    nltk = _ensure_nltk()
    if nltk is None:
        tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]{1,}", (raw_text or "").lower())
        STOP = STOPWORDS_EN()
        freq = Counter(t for t in tokens if len(t) >= 3 and t not in STOP)
        seen, terms = set(), []
        for h in headings or []:
            for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]{1,}", h.lower()):
                w = w.strip("-")
                if len(w) >= 3 and w not in STOP and w not in seen:
                    terms.append(w)
                    seen.add(w)
                    if len(terms) >= max_terms:
                        return terms
        for w, _ in freq.most_common(max_terms * 2):
            if w not in seen:
                terms.append(w)
                seen.add(w)
            if len(terms) >= max_terms:
                break
        return terms

    from nltk.corpus import stopwords  # type: ignore
    from nltk import pos_tag, word_tokenize, BigramCollocationFinder  # type: ignore
    from nltk.metrics import BigramAssocMeasures  # type: ignore

    text = raw_text or ""
    try:
        toks = word_tokenize(text)
    except Exception:
        toks = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]{1,}", text)

    try:
        STOP = set(stopwords.words("english"))
    except Exception:
        STOP = STOPWORDS_EN()

    def _clean(tok: str) -> str:
        tok = tok.lower()
        m = re.fullmatch(r"[a-z0-9][a-z0-9\-]{1,}", tok)
        return m.group(0) if m else ""

    toks = [_clean(t) for t in toks]
    toks = [t.strip("-") for t in toks if t and t not in STOP and len(t) >= 3]

    if not toks:
        return []

    try:
        tagged = pos_tag(toks)
        keep_pos = {"NN", "NNS", "NNP", "NNPS", "JJ", "JJR", "JJS"}
        content_words = [w for (w, p) in tagged if p in keep_pos]
    except Exception:
        content_words = toks

    from collections import Counter
    unigram_freq = Counter(content_words)

    bigrams = []
    try:
        finder = BigramCollocationFinder.from_words(content_words, window_size=2)

        def _valid_bg(bg):
            a, b = bg
            if a == b:
                return False
            if len(a) < 3 or len(b) < 3:
                return False
            return True

        scored = finder.score_ngrams(BigramAssocMeasures.pmi)
        for (a, b), _score in scored[: max_terms * 2]:
            if _valid_bg((a, b)):
                bigrams.append(f"{a} {b}")
            if len(bigrams) >= max_terms:
                break
    except Exception:
        bigrams = []

    seen, terms = set(), []
    for h in headings or []:
        for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]{1,}", h.lower()):
            w = w.strip("-")
            if len(w) >= 3 and w not in STOP and w not in seen:
                terms.append(w)
                seen.add(w)
                if len(terms) >= max_terms:
                    return terms

    for bg in bigrams:
        if bg not in seen:
            terms.append(bg)
            seen.add(bg)
            if len(terms) >= max_terms:
                return terms

    for w, _c in unigram_freq.most_common(max_terms * 2):
        if w not in seen:
            terms.append(w)
            seen.add(w)
            if len(terms) >= max_terms:
                break

    return terms


# =========================
# Embedding validation
# =========================
def _ensure_embedding_shape(doc_data: Dict[str, Any], expected_dim: int = 384) -> None:
    """
    Validate & coerce embeddings to numeric lists with the expected dimension.
    Raises ValueError if any chunk embedding is invalid.
    """
    embs = doc_data.get("embeddings", [])
    chunks = doc_data.get("chunks", [])
    if len(embs) != len(chunks):
        raise ValueError(f"Embedding count {len(embs)} != chunk count {len(chunks)}")

    cleaned = []
    for i, v in enumerate(embs):
        if v is None:
            raise ValueError(f"Chunk {i}: embedding is None")
        try:
            arr = list(v)
        except Exception:
            raise ValueError(f"Chunk {i}: embedding not iterable")

        try:
            arr = [float(x) for x in arr if x is not None]
        except Exception:
            raise ValueError(f"Chunk {i}: embedding contains non-numeric values")

        if len(arr) != expected_dim:
            raise ValueError(
                f"Chunk {i}: embedding dim {len(arr)} != expected {expected_dim}"
            )
        cleaned.append(arr)

    doc_data["embeddings"] = cleaned


# =========================
# Metadata builder (prefers YAML FM + JSON; normalises source_type)
# =========================
def build_metadata_for_doc(
    doc_id: str,
    file_path: str,
    file_type: str,
    metadata_map: Dict[str, Dict[str, Any]],
    fm: Optional[Dict[str, Any]],
    cleaned_text: str,
) -> Dict[str, Any]:
    row = metadata_map.get(doc_id, {})

    # Gather candidate URLs (front matter 'sources[].url' + metadata url)
    urls: List[str] = []
    if fm and isinstance(fm.get("sources"), list):
        for s in fm["sources"]:
            u = (s or {}).get("url")
            if isinstance(u, str) and u.startswith("http"):
                urls.append(u)
    if row.get("url") and isinstance(row["url"], str) and row["url"].startswith("http"):
        urls.append(row["url"])
    urls = list(dict.fromkeys(urls))  # dedupe, preserve order

    # Title
    title = (row.get("title") or (fm or {}).get("title") or Path(file_path).stem)

    # Source name (prefer fm source title/domain; else from metadata)
    source_name = row.get("source_name")
    if not source_name and fm and isinstance(fm.get("sources"), list) and fm["sources"]:
        source_name = (fm["sources"][0].get("title") or _domain(fm["sources"][0].get("url") or "") or "Unknown")

    # Dates
    source_year = row.get("source_year")
    source_month = row.get("source_month")
    precision = (row.get("source_date_precision") or "unknown").lower()

    # Try to parse updatedAt/date from md if missing in metadata
    if (not source_year) and fm:
        updated = fm.get("updatedAt") or fm.get("updated_at") or fm.get("date")
        if updated:
            try:
                di = parse_simple_date(str(updated))
                source_year, source_month, precision = di["year"], di["month"], di["precision"]
            except Exception:
                pass

    # Source type (consolidated)
    source_type_input = row.get("source_type")
    source_type = normalize_source_type(source_type_input, urls, source_name, cleaned_text)

    # Base metadata
    metadata = {
        "title": title,
        "source_type": source_type,
        "hospital_id": row.get("hospital_id"),
        "source_name": source_name or "Unknown",
        "source_year": source_year,
        "source_month": source_month,
        "source_date_precision": precision,
        "source_date_raw": row.get("source_date_raw"),
        "url": urls[0] if urls else (row.get("url") if isinstance(row.get("url"), str) else None),
        "media_type": row.get("media_type") or "document",
        "category": row.get("category"),
        "topic": row.get("topic"),
    }

    # --- merged from dev: derive from repo path, and S3 URL mapping if no URL present ---
    try:
        p_norm = str(Path(file_path).resolve()).replace("\\", "/")
        # repo path → source_type/hospital_id
        if "resources/tenants/" in p_norm:
            metadata["source_type"] = "hospital"
            m = re.search(r"resources/tenants/([^/]+)/", p_norm)
            if m:
                metadata["hospital_id"] = m.group(1)
            else:
                metadata.pop("hospital_id", None)
        elif "resources/national/" in p_norm:
            metadata["source_type"] = "national"
            metadata.pop("hospital_id", None)

        # S3 mapping only if URL absent
        if not metadata.get("url"):
            bucket = (os.getenv("S3_BUCKET") or "").strip()
            tenants_prefix = os.getenv("S3_TENANTS_PREFIX", "tenant").strip()
            national_prefix = os.getenv("S3_NATIONAL_PREFIX", "national").strip()
            if bucket:
                repo_root = project_root.resolve()
                p_abs = Path(file_path).resolve()
                rel = str(p_abs.relative_to(repo_root)).replace("\\", "/")
                s3_key = None
                if rel.startswith("resources/tenants/"):
                    # resources/tenants/<id>/resource/...  → tenant/<id>/resource/...
                    s3_key = rel.replace("resources/tenants/", f"{tenants_prefix}/", 1)
                elif rel.startswith("resources/national/"):
                    s3_key = rel.replace("resources/national/", f"{national_prefix}/", 1)
                if s3_key:
                    # ensure consistent .md suffix and forward slashes
                    s3_key = s3_key.replace("\\", "/")
                    metadata["url"] = f"s3://{bucket}/{s3_key}"

    except Exception:
        pass

    return metadata


# =========================
# Core processing
# =========================
def process_document(
    file_path: str,
    file_type: str,
    metadata_map: Dict[str, Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """
    Extract text (and md front matter), clean, chunk, embed, attach metadata and doc_meta.
    Returns a doc_data dict, or a special dict with needs_ocr flag (no chunks) for scan-only PDFs, or None to skip.
    """
    # Correct mislabelled PDFs under html folder
    use_type = "pdf" if is_pdf_file(file_path) else file_type

    page_blobs: List[Dict[str, Any]] = []
    raw_text = ""
    chunk_side_meta: List[Dict[str, Any]] = []
    fm: Dict[str, Any] = {}

    if use_type == "pdf":
        # Try page-aware extraction first (for headings/sections)
        page_blobs = _extract_pdf_pages_with_headings(file_path)

        cleaned_pages: List[Tuple[int, str, List[str]]] = []
        for p in page_blobs:
            ctext = clean_text(p["text"])
            ctext = sanitize_for_db(ctext, keep_paragraphs=True)
            cleaned_pages.append((p["page_num"], ctext, p["headings"]))

        PAGE_SEP = "\n\n"
        raw_text = PAGE_SEP.join(ct for _, ct, _ in cleaned_pages).strip()
        used_fallback = False
        used_pdftotext = False

        if not raw_text.strip():
            # Fallback chain with shared helper
            alt = ""
            if pdfminer_extract_text is not None:
                try:
                    alt = pdfminer_extract_text(file_path) or ""
                except Exception:
                    alt = ""
            if not alt and _pdftotext_available():
                alt = _pdftotext_extract(file_path) or ""
            if len((alt or "").strip()) >= 80:
                raw_text = sanitize_for_db(clean_text(alt), keep_paragraphs=True)
                used_fallback = True
                # light signal for pdftotext
                used_pdftotext = (alt and "pdftxt.tmp" not in alt)

        if not raw_text.strip():
            logger.warning(f"PDF has no extractable text (even fallbacks): {file_path}")
            # Return a special dict signaling OCR needed; skip DB write
            return dict(
                doc_id=safe_filename(Path(file_path).stem),
                file_path=file_path,
                file_type=use_type,
                chunks=[],
                embeddings=[],
                chunk_meta=[],
                metadata={},
                doc_meta={
                    "file_type": "pdf",
                    "page_start": 1,
                    "page_end": None,
                    "page_count": None,
                    "chunk_count": 0,
                    "char_count": 0,
                    "sections": [],
                    "index_terms": [],
                    "ingest_flags": {"has_text": False, "has_chunk_meta": False, "needs_ocr": True},
                    "ingest_version": 4,
                },
            )

        # If we reach here we have raw_text
        # Use semantic chunking instead of character-based
        chunks = chunk_text_semantic_preset_medium(raw_text)

        if used_fallback or not page_blobs:
            # No reliable page/headings → empty meta per chunk
            chunk_side_meta = [dict(page_start=None, page_end=None, section=None) for _ in chunks]
        else:
            # Build index map from the per-page cleaned texts (for page ranges)
            page_ranges: List[Tuple[int, int, int, List[str]]] = []
            pos = 0
            for page_num, txt, heads in cleaned_pages:
                start = pos
                pos += len(txt)
                end = pos
                page_ranges.append((start, end, page_num, heads))
                pos += len(PAGE_SEP)

            # Map chunk spans to page ranges + first heading in range
            chunk_positions: List[int] = []
            cursor = 0
            for ch in chunks:
                idx = raw_text.find(ch, cursor)
                if idx < 0:
                    idx = cursor
                chunk_positions.append(idx)
                cursor = idx + len(ch)

            def map_chunk_span_to_meta(start: int, ln: int) -> Dict[str, Any]:
                cs, ce = start, start + ln
                span_pages, span_heads = [], []
                for rs, re, pnum, heads in page_ranges:
                    if re <= cs or rs >= ce:
                        continue
                    span_pages.append(pnum)
                    for h in heads:
                        if h and h not in span_heads:
                            span_heads.append(h)
                return dict(
                    page_start=min(span_pages) if span_pages else None,
                    page_end=max(span_pages) if span_pages else None,
                    section=(span_heads[0] if span_heads else None),
                    chunking_strategy="semantic_llamaindex_medium",
                )

            chunk_side_meta = [
                map_chunk_span_to_meta(start, len(ch))
                for start, ch in zip(chunk_positions, chunks)
            ]

    elif use_type == "html":
        raw = read_html(file_path)
        if len((raw or "").strip()) < 80:
            logger.warning(f"HTML too short after extraction: {file_path}")
            return None
        raw_text = sanitize_for_db(clean_text(raw), keep_paragraphs=True)
        if not raw_text or not raw_text.strip():
            logger.warning(f"HTML has no meaningful text after cleaning: {file_path}")
            return None
        chunks = chunk_text_semantic_preset_medium(raw_text)
        if not chunks and raw_text.strip():
            chunks = [raw_text[:900]]
        chunk_side_meta = [dict(page_start=None, page_end=None, section=None) for _ in chunks]

    elif use_type in ("txt", "text"):
        raw_text = sanitize_for_db(clean_text(read_txt(file_path)), keep_paragraphs=True)
        # Use semantic chunking for text files too
        chunks = chunk_text_semantic_preset_medium(raw_text)
        if not chunks and raw_text.strip():
            chunks = [raw_text[:900]]
        chunk_side_meta = [dict(page_start=None, page_end=None, section=None) for _ in chunks]

    elif use_type in ("md", "markdown"):
        fm, body = read_markdown_with_fm(file_path)
        # strip front-matter for the "plain text" view used by meta/char_count
        body_no_fm = re.sub(r"^---.*?---", "", body, flags=re.S).strip()

        # Try converting to HTML→text for better link handling (optional)
        text_converted = None
        try:
            import markdown
            html_converted = markdown.markdown(body_no_fm)
            soup = BeautifulSoup(html_converted, "lxml")

            # Preserve links as "text (url)"
            for a in soup.find_all("a"):
                href = a.get("href", "")
                if href and not href.startswith("#"):
                    display = a.get_text(" ", strip=True)
                    a.replace_with(f"{display} ({href})")

            text_converted = soup.get_text("\n", strip=True)
        except Exception:
            text_converted = None  # fallback to raw MD body if markdown isn't available

        candidate = text_converted if (text_converted and len(text_converted) > len(body_no_fm) / 2) else body_no_fm
        candidate = _fix_text(candidate)

        # gentle: no aggressive artifact filtering for MD
        raw_text = sanitize_for_db(candidate, keep_paragraphs=True)

        # Use semantic chunking for markdown
        chunks = chunk_text_semantic_preset_medium(raw_text)
        if not chunks and raw_text.strip():
            chunks = [raw_text[:2000]]  # Semantic chunks are larger

        # no page/section meta for MD (by design)
        chunk_side_meta = [dict(page_start=None, page_end=None, section=None) for _ in chunks]

    else:
        logger.warning(f"Unsupported file_type={file_type} for {file_path}")
        return None

    if not raw_text or not raw_text.strip():
        if use_type == "pdf":
            logger.warning(f"PDF has no extractable text (scan-only?): {file_path}")
        return None

    if not chunks:
        logger.warning(f"No chunks generated for {file_path} (char_count={len(raw_text) if raw_text else 0})")
        return None

    # Build doc_id and metadata
    doc_id = safe_filename(Path(file_path).stem)
    metadata = build_metadata_for_doc(doc_id, file_path, use_type, metadata_map, fm, raw_text)

    # PDF sections list for doc_meta
    sections: List[str] = []
    if use_type == "pdf" and page_blobs:
        seen_sec = set()
        for p in page_blobs:
            for h in p.get("headings", []) or []:
                if h and h not in seen_sec:
                    sections.append(h)
                    seen_sec.add(h)

    # Index terms
    index_terms = _extract_index_terms(raw_text, sections, max_terms=40)

    # Embed
    logger.info(f"Embedding {len(chunks)} chunks for doc_id={doc_id}")
    embeddings = embed_texts(chunks)

    # Assemble doc_meta
    doc_meta = {
        "file_type": use_type,
        "page_start": 1 if use_type == "pdf" else None,
        "page_end": (len(page_blobs) if use_type == "pdf" else None),
        "page_count": (len(page_blobs) if use_type == "pdf" else None),
        "chunk_count": len(chunks),
        "char_count": len(raw_text),
        "sections": sections,
        "index_terms": index_terms,
        "ingest_flags": {"has_text": True, "has_chunk_meta": use_type == "pdf"},
        "ingest_version": 4,
    }

    return dict(
        doc_id=doc_id,
        file_path=file_path,
        file_type=use_type,
        raw_text=raw_text,
        chunks=chunks,
        embeddings=embeddings,
        chunk_meta=chunk_side_meta,
        metadata=metadata,
        doc_meta=doc_meta,
    )


# =========================
# DB upsert with advisory lock
# =========================
def upsert_document_to_db(conn: "psycopg.Connection", doc_data: Dict[str, Any]) -> None:
    def _norm_source_type(st: Any) -> str:
        stype = (str(st).strip().lower()) if st else ""
        return stype if stype in {"hospital", "national", "state"} else "national"

    metadata = doc_data.get("metadata", {})
    doc_id = doc_data.get("doc_id")
    doc_meta = doc_data.get("doc_meta", {})

    if not doc_id:
        raise ValueError("doc_id is required")

    _ensure_embedding_shape(doc_data, expected_dim=384)

    with conn.cursor() as cur:
        # Advisory lock per doc
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s));", (doc_id,))

        # --- merged: dev tenant insert (harmless if absent) ---
        if metadata.get("hospital_id"):
            cur.execute(
                "INSERT INTO tenants(tenant_id) VALUES (%s) ON CONFLICT DO NOTHING;",
                (metadata["hospital_id"],),
            )

        # Upsert docs (store doc_meta JSON as well)
        cur.execute(
            """
            INSERT INTO docs (
                doc_id, source_type, hospital_id, source_name,
                source_year, source_month, source_date_precision, source_date_raw,
                category, topic, url, media_type, title, meta
            ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (doc_id) DO UPDATE SET
                source_type = EXCLUDED.source_type,
                hospital_id = EXCLUDED.hospital_id,
                source_name = EXCLUDED.source_name,
                source_year = EXCLUDED.source_year,
                source_month = EXCLUDED.source_month,
                source_date_precision = EXCLUDED.source_date_precision,
                source_date_raw = EXCLUDED.source_date_raw,
                category = EXCLUDED.category,
                topic = EXCLUDED.topic,
                url = EXCLUDED.url,
                media_type = EXCLUDED.media_type,
                title = EXCLUDED.title,
                meta = EXCLUDED.meta
            """,
            (
                doc_id,
                _norm_source_type(metadata.get("source_type")),
                metadata.get("hospital_id"),
                metadata.get("source_name") or doc_id,
                metadata.get("source_year"),
                metadata.get("source_month"),
                (metadata.get("source_date_precision") or "unknown").lower(),
                metadata.get("source_date_raw"),
                metadata.get("category"),
                metadata.get("topic") or doc_id,
                metadata.get("url"),
                metadata.get("media_type") or "document",
                metadata.get("title") or "Untitled",
                Json(doc_meta),
            ),
        )

        # Replace semantic chunks for this doc
        cur.execute("DELETE FROM chunks_semantic WHERE doc_id = %s", (doc_id,))
        for ch_text, embedding, cmeta in zip(
            doc_data.get("chunks", []),
            doc_data.get("embeddings", []),
            doc_data.get("chunk_meta", []),
        ):
            safe_text = finalize_for_db(ch_text)
            cur.execute(
                """
                INSERT INTO chunks_semantic (
                    chunk_id, doc_id, text, start_sec, end_sec, caption_type, embedding, meta
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (
                    str(uuid.uuid4()),
                    doc_id,
                    safe_text,
                    None,
                    None,
                    "text",
                    embedding,
                    Json(cmeta),
                ),
            )


# =========================
# Discovery (merged)
# =========================
def discover_documents(base: str = "data") -> List[Tuple[str, str]]:
    """
    Discover eligible documents:
    - PDFs:   data/pdfs/**/*.pdf
    - HTML:   data/html/**/*.htm*
    - MD:     data/markdown/**/*.md  + data/text/**/*.md + data/text/**/*.markdown
    - TXT:    data/text/**/*.txt
    - ALSO dev paths: resources/tenants/**/*.md, resources/national/**/*.md
    """
    p = Path(base)

    pdfs = [(str(f), "pdf") for f in p.glob("pdfs/**/*.pdf")]
    htmls = [(str(f), "html") for f in p.glob("html/**/*.htm*")]
    mds_markdown_dir = [(str(f), "md") for f in p.glob("markdown/**/*.md")]
    mds_text_dir = [(str(f), "md") for f in p.glob("text/**/*.md")] + [(str(f), "markdown") for f in p.glob("text/**/*.markdown")]
    txts = [(str(f), "txt") for f in p.glob("text/**/*.txt")]

    # --- merged: dev resource discovery ---
    # Prioritize resources/tenants and resources/national over data/markdown
    res_tenant = [(str(f), "md") for f in Path("resources/tenants").glob("**/*.md")]
    res_nat = [(str(f), "md") for f in Path("resources/national").glob("**/*.md")]

    # Process resources BEFORE data/markdown to ensure tenant files are ingested first
    all_files = pdfs + htmls + res_tenant + res_nat + mds_markdown_dir + mds_text_dir + txts
    allowed_exts = (".pdf", ".html", ".htm", ".md", ".markdown", ".txt")

    valid: List[Tuple[str, str]] = []
    for path, ftype in all_files:
        if validate_file_path(path, allowed_extensions=allowed_exts):
            # Correct mislabelled PDFs discovered under html
            if ftype == "html" and is_pdf_file(path):
                valid.append((path, "pdf"))
            else:
                valid.append((path, ftype))
        else:
            # Always include markdown even if validator rejects (content often valid)
            if Path(path).suffix.lower() in (".md", ".markdown"):
                valid.append((path, "md"))
    return valid


# =========================
# Main: dedup then full process
# =========================
def main():
    logger.info("🚀 Starting document ingestion pipeline")
    db_url = get_db_url()
    try:
        ensure_schema(db_url)
    except Exception as e:
        logger.error(f"Failed to ensure schema via Alembic: {e}")
        sys.exit(1)

    metadata_map = load_metadata_map()

    documents = discover_documents()
    logger.info(f"Discovered {len(documents)} candidate files")

    # Explicit folder-based ordering to ensure HTML first (then PDF, then MD, then TXT)
    # This keeps behaviour you shipped: HTML may be overwritten by PDF of same doc_id later.
    priority_order = {"html": 1, "pdf": 2, "md": 3, "markdown": 3, "txt": 4, "text": 4}
    documents.sort(key=lambda x: priority_order.get(x[1], 99))

    if not documents:
        logger.error("No documents found in data/pdfs, data/html, data/markdown, data/text or resources/*")
        sys.exit(1)

    # Persistent dedupe registry (content-hash on CLEANED TEXT)
    registry = load_hash_registry()
    needs_ocr_list: List[str] = []   # track scan-only PDFs

    processed = skipped = failed = 0
    with psycopg.connect(db_url) as conn:
        register_vector(conn)

        for file_path, file_type in documents:
            logger.info(f"Processing: {file_path} ({file_type})")
            try:
                # 1) Extract minimal text to compute content hash quickly (with PDF fallbacks)
                if file_type == "pdf" or is_pdf_file(file_path):
                    # lightweight read just for hash (uses pdfminer/pdftotext fallback)
                    raw = ""
                    if pdfminer_extract_text is not None:
                        try:
                            raw = pdfminer_extract_text(file_path) or ""
                        except Exception:
                            raw = ""
                    if not raw and _pdftotext_available():
                        raw = _pdftotext_extract(file_path) or ""
                    if not raw.strip():
                        needs_ocr_list.append(file_path)
                        logger.warning(f"🛈 No extractable text (scan-only?): {file_path}")
                        skipped += 1
                        continue
                elif file_type == "html":
                    raw = read_html(file_path)
                elif file_type == "txt":
                    raw = read_txt(file_path)
                else:
                    fm, body = read_markdown_with_fm(file_path)
                    raw = body

                cleaned_for_hash = clean_text(raw or "")
                if not cleaned_for_hash:
                    logger.warning(f"No text (hash step) from {file_path}, skipping")
                    skipped += 1
                    continue

                content_hash = sha256_of_text(cleaned_for_hash)

                # Skip if exact same content seen before (hashes) OR same path+hash
                # BUT prioritize resources/tenants/ and resources/national/ documents over data/markdown/
                already_by_path = registry["paths"].get(file_path) == content_hash
                already_by_hash = content_hash in registry["hashes"]

                is_tenant_doc = "resources/tenants/" in file_path or "resources/national/" in file_path
                is_markdown_doc = "data/markdown/" in file_path

                # Case 1: This is a data/markdown file that duplicates a tenant/national file
                # -> Skip the data/markdown file (tenant files have priority)
                if already_by_hash and is_markdown_doc:
                    # Check if a tenant/national version exists with same content
                    tenant_version_exists = False
                    for existing_path, existing_hash in registry["paths"].items():
                        if existing_hash == content_hash and ("resources/tenants/" in existing_path or "resources/national/" in existing_path):
                            tenant_version_exists = True
                            logger.info(f"⏩ Skipping data/markdown/ file (tenant version exists): {file_path} (tenant: {existing_path})")
                            break

                    if tenant_version_exists:
                        skipped += 1
                        continue

                # Case 2: This is a tenant/national file that duplicates a data/markdown file
                # -> Replace the data/markdown version with the tenant version
                if already_by_hash and is_tenant_doc:
                    # Check if the existing document is from data/markdown/
                    existing_doc_path = None
                    for existing_path, existing_hash in registry["paths"].items():
                        if existing_hash == content_hash and "data/markdown/" in existing_path:
                            existing_doc_path = existing_path
                            break

                    if existing_doc_path:
                        logger.info(f"🔄 Replacing data/markdown/ document with tenant/national version: {existing_doc_path} -> {file_path}")
                        # Remove the old document from registry
                        if existing_doc_path in registry["paths"]:
                            del registry["paths"][existing_doc_path]
                        # Delete the old document from database
                        old_doc_id = safe_filename(Path(existing_doc_path).stem)
                        try:
                            with conn.cursor() as cur:
                                cur.execute("DELETE FROM chunks_semantic WHERE doc_id = %s", (old_doc_id,))
                                cur.execute("DELETE FROM docs WHERE doc_id = %s", (old_doc_id,))
                                logger.info(f"🗑️ Deleted old document from database: {old_doc_id}")
                        except Exception as e:
                            logger.warning(f"Failed to delete old document {old_doc_id}: {e}")
                        # Continue processing this tenant document
                    else:
                        # Duplicate tenant file (same content from another tenant path)
                        logger.info(f"🧹 Skipping duplicate tenant/national document (hash match): {file_path}")
                        registry["paths"][file_path] = content_hash  # keep mapping fresh
                        skipped += 1
                        continue

                # Case 3: Normal duplicate handling (same path, or duplicate non-tenant/markdown files)
                elif already_by_path or already_by_hash:
                    logger.info(f"🧹 Skipping duplicate document (hash match): {file_path}")
                    registry["paths"][file_path] = content_hash  # keep mapping fresh
                    skipped += 1
                    continue

                # 2) Full processing (chunk + embed + DB upsert)
                doc_data = process_document(file_path, file_type, metadata_map)

                # OCR-needed sentinel dict
                if isinstance(doc_data, dict) and not doc_data.get("chunks"):
                    meta = doc_data.get("doc_meta", {}) or {}
                    flags = meta.get("ingest_flags", {}) or {}
                    if flags.get("needs_ocr"):
                        needs_ocr_list.append(file_path)
                        logger.warning(f"Needs OCR: {file_path}")
                    # Skip DB write for OCR-needed docs
                    continue

                if not doc_data:
                    logger.warning(f"Skipped (no text/chunks): {file_path}")
                    continue

                _ensure_embedding_shape(doc_data, expected_dim=384)

                with conn.transaction():
                    upsert_document_to_db(conn, doc_data)

                # 3) Persist dedupe registry
                registry["hashes"].add(content_hash)
                registry["paths"][file_path] = content_hash
                processed += 1
                logger.info(f"Upsert OK: {file_path}")

            except Exception as e:
                failed += 1
                logger.error(f"❌ Failed to process {file_path}: {e}", exc_info=True)
                try:
                    conn.rollback()
                except Exception:
                    pass

        logger.info(f"✅ Ingestion complete. Success: {processed}, Skipped: {skipped}, Failed: {failed}")
        if needs_ocr_list:
            logger.warning(f"🛈 {len(needs_ocr_list)} files likely need OCR (no extractable text):")
            for p in needs_ocr_list[:50]:
                logger.warning(f"  - {p}")

    save_hash_registry(registry)


if __name__ == "__main__":
    main()