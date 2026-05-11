"""
Heading-Grouped Chunking Pipeline for Solara Phase 2
=====================================================

Groups extracted JSON sections by heading, merges small sections,
splits oversized ones at sentence boundaries, and produces chunks
optimised for both embedding search and LLM context.

Each chunk has:
  - text: full merged content (sent to LLM for answer generation)
  - embed_text: title + heading + content preview (for dense embedding)
  - keywords: inherited from all sections under that heading (for BM25)
  - breadcrumb: navigation path (for citations)
  - source_type: "national" or "hospital"
  - hospital_id: null, "peter_mac", or "rch"

Supports configurable chunk sizes for A/B testing:
  - 128 tokens (~400 chars)  — best embedding quality, more chunks needed
  - 256 tokens (~800 chars)  — balanced (recommended)
  - 384 tokens (~1200 chars) — richer context, embedding quality drops

Usage:
    cd solara-ds-dev

    # Default (256 tokens)
    python scripts/chunk_documents.py

    # Generate all 3 variants for benchmarking
    python scripts/chunk_documents.py --benchmark

    # Custom chunk size
    python scripts/chunk_documents.py --chunk-tokens 384

    # Single file test
    python scripts/chunk_documents.py --file data/extracted/tenant/national/understanding-immunotherapy.json
"""

import os
import re
import sys
import json
import hashlib
import argparse
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from collections import OrderedDict

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ============================================================
# CONFIGURATION
# ============================================================
NATIONAL_DIR = "data/extracted/tenant/national"
HOSPITAL_DIR = "data/extracted/tenant/hospital"
OUTPUT_DIR = "data/chunked"

# Chunk size presets (in tokens, 1 token ~ 3.2 chars for medical English)
CHUNK_PRESETS = {
    128: {"name": "small", "max_chars": 400, "overlap_chars": 80, "desc": "Best embedding quality"},
    256: {"name": "medium", "max_chars": 800, "overlap_chars": 120, "desc": "Balanced (recommended)"},
    384: {"name": "large", "max_chars": 1200, "overlap_chars": 160, "desc": "Richer context"},
}

DEFAULT_CHUNK_TOKENS = 256

# Token-to-char ratio (conservative estimate for medical English)
CHARS_PER_TOKEN = 3.2


# ============================================================
# TENANT DETECTION
# ============================================================
def detect_tenant(file_path: str) -> Tuple[str, Optional[str]]:
    """Infer source_type and hospital_id from file path and name."""
    file_path = str(file_path)
    file_name = Path(file_path).stem.lower()

    if "hospital" in file_path.lower():
        if file_name.startswith("peter_mac_") or "peter_mac" in file_name:
            return "hospital", "peter_mac"
        elif file_name.startswith("rch_") or "rch" in file_name:
            return "hospital", "rch"
        else:
            parts = file_name.split("_")
            if len(parts) >= 2:
                return "hospital", "_".join(parts[:2])
            return "hospital", file_name.split("-")[0]

    return "national", None


# ============================================================
# TEXT UTILITIES
# ============================================================
def estimate_tokens(text: str) -> int:
    """Estimate token count from character length."""
    return int(len(text) / CHARS_PER_TOKEN)


def split_sentences(text: str) -> List[str]:
    """Split text into sentences, preserving list items."""
    sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z\u2022\-\d])', text)
    expanded = []
    for s in sentences:
        parts = re.split(r'\n(?=[\u2022\-\*\d])', s)
        expanded.extend(parts)
    return [s.strip() for s in expanded if s.strip()]


def clean_content(text: str) -> str:
    """Clean content text."""
    if not text:
        return ""
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\b\d+\s*\|\s*', '', text)
    return text.strip()


def generate_chunk_id(source: str, heading: str, index: int) -> str:
    """Generate a deterministic chunk ID."""
    raw = f"{source}::{heading}::{index}"
    return hashlib.md5(raw.encode()).hexdigest()[:12]


# ============================================================
# HEADING GROUPER
# ============================================================
def group_by_heading(sections: List[Dict[str, Any]]) -> OrderedDict:
    """Group sections by their heading, preserving document order."""
    groups = OrderedDict()
    for section in sections:
        heading = section.get("heading", "").strip()
        if not heading:
            heading = "Introduction"
        if heading not in groups:
            groups[heading] = []
        groups[heading].append(section)
    return groups


# ============================================================
# CORE CHUNKING LOGIC
# ============================================================
def chunk_heading_group(
    heading: str,
    sections: List[Dict[str, Any]],
    doc_title: str,
    source_type: str,
    hospital_id: Optional[str],
    max_chars: int,
    overlap_chars: int,
) -> List[Dict[str, Any]]:
    """
    Chunk a group of sections under the same heading.

    Strategy:
    1. Merge all content under this heading
    2. If total < max_chars -> one chunk
    3. If total > max_chars -> split at sentence boundaries with overlap
    4. Build embed_text (short, for embedding) and text (full, for LLM)
    """
    all_content = []
    all_keywords = set()
    all_subheadings = []
    pages = []

    # Stopwords for keyword extraction from headings (same as ATO project)
    kw_stop = {
        'and', 'or', 'the', 'for', 'to', 'of', 'in', 'an', 'a', 'is', 'on',
        'at', 'by', 'from', 'as', 'if', 'you', 'your', 'how', 'what', 'when',
        'are', 'can', 'will', 'may', 'be', 'it', 'its', 'this', 'that', 'with',
        'about', 'after', 'before', 'during', 'not', 'more', 'other', 'some',
        'do', 'does', 'did', 'my', 'me', 'we', 'our', 'much', 'many', 'i',
        'who', 'where', 'why', 'which', 'have', 'has', 'had', 'been', 'being',
        'should', 'could', 'would', 'there', 'these', 'those', 'than',
    }

    for section in sections:
        content = clean_content(section.get("content", ""))
        if content:
            all_content.append(content)
        for kw in section.get("keywords", []):
            all_keywords.add(kw.lower())
        sub = section.get("subheading")
        if sub and sub not in all_subheadings:
            all_subheadings.append(sub)
        page = section.get("page")
        if page is not None:
            pages.append(page)

    # ── KEY CHANGE: Extract heading + subheading words into keywords ──
    # Same pattern as ATO project: heading terms become searchable keywords
    def extract_terms(text):
        """Extract meaningful words from a heading/subheading."""
        words = re.sub(r'[^\w\s\-]', ' ', text.lower()).split()
        return [w for w in words if w not in kw_stop and len(w) > 1]

    # Add heading words as keywords
    if heading:
        all_keywords.update(extract_terms(heading))

    # Add subheading words as keywords (these are the most specific terms)
    for sub in all_subheadings:
        all_keywords.update(extract_terms(sub))

    # Add doc_title words as keywords
    if doc_title:
        all_keywords.update(extract_terms(doc_title))

    # Add multi-word phrases from headings (e.g., "ovarian cancer", "side effects")
    # Only short phrases (2-4 words), not full question subheadings
    if heading:
        heading_lower = heading.lower().strip()
        heading_words = heading_lower.split()
        if 2 <= len(heading_words) <= 4:
            all_keywords.add(heading_lower)
    for sub in all_subheadings:
        sub_lower = sub.lower().strip()
        # Skip question-style subheadings ("What are the symptoms?")
        if sub_lower.startswith(('what ', 'how ', 'when ', 'where ', 'why ', 'who ', 'which ', 'can ', 'should ', 'will ', 'is ', 'are ')):
            # Extract just the meaningful part: "What are the symptoms?" → "symptoms"
            # Already handled by extract_terms above
            continue
        sub_words = sub_lower.split()
        if 2 <= len(sub_words) <= 4:
            all_keywords.add(sub_lower)

    merged_content = "\n\n".join(all_content)
    if not merged_content.strip():
        return []

    # Build breadcrumb
    breadcrumb = doc_title
    if heading and heading != doc_title:
        breadcrumb = f"{doc_title} > {heading}"

    base_meta = {
        "heading": heading,
        "subheadings": all_subheadings,
        "keywords": sorted(all_keywords),
        "breadcrumb": breadcrumb,
        "source_type": source_type,
        "hospital_id": hospital_id,
        "doc_title": doc_title,
        "pages": sorted(set(pages)) if pages else [],
    }

    # Single chunk if small enough
    if len(merged_content) <= max_chars:
        embed_text = _build_embed_text(doc_title, heading, all_subheadings, merged_content)
        chunk = {"text": merged_content, "embed_text": embed_text, **base_meta}
        return [chunk]

    # Split at sentence boundaries
    sentences = split_sentences(merged_content)
    if not sentences:
        return []

    chunks = []
    current_sentences = []
    current_len = 0

    for sentence in sentences:
        sentence_len = len(sentence)

        if current_len + sentence_len > max_chars and current_sentences:
            # Emit current chunk
            chunk_text = " ".join(current_sentences)
            embed_text = _build_embed_text(doc_title, heading, all_subheadings, chunk_text)
            chunks.append({"text": chunk_text, "embed_text": embed_text, **base_meta})

            # Overlap: keep last N chars worth of sentences
            overlap_sentences = []
            overlap_len = 0
            for s in reversed(current_sentences):
                if overlap_len + len(s) > overlap_chars:
                    break
                overlap_sentences.insert(0, s)
                overlap_len += len(s)

            current_sentences = overlap_sentences
            current_len = overlap_len

        current_sentences.append(sentence)
        current_len += sentence_len

    # Emit final chunk
    if current_sentences:
        chunk_text = " ".join(current_sentences)
        embed_text = _build_embed_text(doc_title, heading, all_subheadings, chunk_text)
        chunks.append({"text": chunk_text, "embed_text": embed_text, **base_meta})

    return chunks


def _build_embed_text(
    doc_title: str,
    heading: str,
    subheadings: List[str],
    content: str,
) -> str:
    """
    Build embed_text — optimised for the embedding model.

    all-MiniLM-L6-v2 truncates at 256 tokens (~800 chars).
    We target ~600 chars for embed_text to leave headroom.
    """
    EMBED_MAX_CHARS = 600

    prefix_parts = [f"Title: {doc_title}"]
    if heading and heading != doc_title:
        prefix_parts.append(f"Heading: {heading}")
    if subheadings:
        prefix_parts.append(f"Subheading: {', '.join(subheadings[:2])}")

    prefix = " | ".join(prefix_parts) + " | "
    remaining = EMBED_MAX_CHARS - len(prefix)

    if remaining <= 50:
        return f"{heading}: {content[:EMBED_MAX_CHARS]}"

    content_preview = content[:remaining].rsplit(" ", 1)[0] if len(content) > remaining else content
    return prefix + content_preview


# ============================================================
# DOCUMENT CHUNKER
# ============================================================
def chunk_document(
    json_path: str,
    max_chars: int,
    overlap_chars: int,
) -> Dict[str, Any]:
    """Chunk a single extracted JSON document."""
    file_path = Path(json_path)
    doc_name = file_path.stem

    source_type, hospital_id = detect_tenant(json_path)

    with open(json_path, "r", encoding="utf-8") as f:
        sections = json.load(f)

    if not sections:
        logger.warning(f"  {doc_name}: No sections found")
        return {"document": doc_name, "chunks": [], "stats": {
            "document": doc_name, "source_type": source_type, "hospital_id": hospital_id,
            "input_sections": 0, "output_chunks": 0,
        }}

    doc_title = doc_name.replace("-", " ").replace("_", " ").title()
    heading_groups = group_by_heading(sections)

    all_chunks = []
    for heading, group_sections in heading_groups.items():
        chunks = chunk_heading_group(
            heading=heading, sections=group_sections, doc_title=doc_title,
            source_type=source_type, hospital_id=hospital_id,
            max_chars=max_chars, overlap_chars=overlap_chars,
        )
        all_chunks.extend(chunks)

    # Assign chunk IDs
    for i, chunk in enumerate(all_chunks):
        chunk["chunk_id"] = generate_chunk_id(doc_name, chunk.get("heading", ""), i)
        chunk["chunk_index"] = i
        chunk["doc_id"] = doc_name

    # Stats
    text_lengths = [len(c["text"]) for c in all_chunks]
    embed_lengths = [len(c["embed_text"]) for c in all_chunks]

    stats = {
        "document": doc_name,
        "source_type": source_type,
        "hospital_id": hospital_id,
        "input_sections": len(sections),
        "heading_groups": len(heading_groups),
        "output_chunks": len(all_chunks),
        "avg_chunk_chars": sum(text_lengths) / len(text_lengths) if text_lengths else 0,
        "avg_chunk_tokens": sum(text_lengths) / len(text_lengths) / CHARS_PER_TOKEN if text_lengths else 0,
        "min_chunk_chars": min(text_lengths) if text_lengths else 0,
        "max_chunk_chars": max(text_lengths) if text_lengths else 0,
        "avg_embed_chars": sum(embed_lengths) / len(embed_lengths) if embed_lengths else 0,
        "total_keywords": len(set(kw for c in all_chunks for kw in c.get("keywords", []))),
    }

    return {"document": doc_name, "chunks": all_chunks, "stats": stats}


# ============================================================
# BATCH PROCESSING
# ============================================================
def chunk_all_documents(
    max_chars: int,
    overlap_chars: int,
    single_file: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Chunk all extracted documents (national + hospital)."""
    all_results = []

    if single_file:
        if not os.path.exists(single_file):
            logger.error(f"File not found: {single_file}")
            return []
        result = chunk_document(single_file, max_chars, overlap_chars)
        all_results.append(result)
    else:
        # National
        national_dir = Path(NATIONAL_DIR)
        if national_dir.exists():
            json_files = sorted(national_dir.glob("*.json"))
            logger.info(f"Found {len(json_files)} national documents")
            for jf in json_files:
                result = chunk_document(str(jf), max_chars, overlap_chars)
                all_results.append(result)
                logger.info(f"  {result['stats']['document']}: {result['stats']['input_sections']} sections -> {result['stats']['output_chunks']} chunks")
        else:
            logger.warning(f"National directory not found: {NATIONAL_DIR}")

        # Hospital
        hospital_dir = Path(HOSPITAL_DIR)
        if hospital_dir.exists():
            json_files = sorted(hospital_dir.glob("*.json"))
            logger.info(f"Found {len(json_files)} hospital documents")
            for jf in json_files:
                result = chunk_document(str(jf), max_chars, overlap_chars)
                all_results.append(result)
                logger.info(f"  {result['stats']['document']}: {result['stats']['input_sections']} sections -> {result['stats']['output_chunks']} chunks (hospital: {result['stats']['hospital_id']})")
        else:
            logger.info(f"No hospital directory found: {HOSPITAL_DIR}")

    return all_results


# ============================================================
# OUTPUT
# ============================================================
def save_chunks(all_results: List[Dict[str, Any]], output_dir: str, label: str = ""):
    """Save chunked documents to output directory."""
    os.makedirs(output_dir, exist_ok=True)

    all_chunks = []
    for result in all_results:
        all_chunks.extend(result.get("chunks", []))

    suffix = f"_{label}" if label else ""

    # All chunks in one file (for ingestion)
    all_chunks_path = os.path.join(output_dir, f"all_chunks{suffix}.json")
    with open(all_chunks_path, "w", encoding="utf-8") as f:
        json.dump(all_chunks, f, indent=2, ensure_ascii=False)
    logger.info(f"Saved {len(all_chunks)} chunks to {all_chunks_path}")

    # Per-document chunks (for debugging)
    per_doc_dir = os.path.join(output_dir, f"per_document{suffix}")
    os.makedirs(per_doc_dir, exist_ok=True)
    for result in all_results:
        doc_name = result.get("document", "unknown")
        doc_path = os.path.join(per_doc_dir, f"{doc_name}.json")
        with open(doc_path, "w", encoding="utf-8") as f:
            json.dump(result["chunks"], f, indent=2, ensure_ascii=False)

    # Stats
    stats_path = os.path.join(output_dir, f"chunking_stats{suffix}.json")
    stats = [r["stats"] for r in all_results if "stats" in r]
    with open(stats_path, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2, ensure_ascii=False)

    return all_chunks_path


def print_summary(all_results: List[Dict[str, Any]], chunk_tokens: int):
    """Print chunking summary table."""
    preset = CHUNK_PRESETS.get(chunk_tokens, {})
    preset_name = preset.get("name", "custom")

    print(f"\n{'='*70}")
    print(f"CHUNKING SUMMARY  |  {preset_name} ({chunk_tokens} tokens, ~{int(chunk_tokens * CHARS_PER_TOKEN)} chars)")
    print(f"{'='*70}")

    total_sections = 0
    total_chunks = 0

    print(f"\n  {'Document':<45} {'Sections':>8} {'Chunks':>8} {'Avg Chars':>9} {'Type':>10}")
    print(f"  {'-'*82}")

    for r in all_results:
        s = r.get("stats", {})
        doc = s.get("document", "?")[:43]
        sections = s.get("input_sections", 0)
        chunks = s.get("output_chunks", 0)
        avg_chars = s.get("avg_chunk_chars", 0)
        src = s.get("source_type", "?")
        hosp = s.get("hospital_id")
        type_str = f"{src}/{hosp}" if hosp else src

        total_sections += sections
        total_chunks += chunks

        print(f"  {doc:<45} {sections:>8} {chunks:>8} {avg_chars:>8.0f} {type_str:>10}")

    print(f"  {'-'*82}")
    print(f"  {'TOTAL':<45} {total_sections:>8} {total_chunks:>8}")

    # Distribution
    all_chunks = [c for r in all_results for c in r.get("chunks", [])]
    if all_chunks:
        lengths = [len(c["text"]) for c in all_chunks]
        embed_lengths = [len(c["embed_text"]) for c in all_chunks]
        print(f"\n  Chunk text stats:")
        print(f"    Min: {min(lengths)} chars  |  Avg: {sum(lengths)/len(lengths):.0f} chars  |  Max: {max(lengths)} chars")
        print(f"    Median: {sorted(lengths)[len(lengths)//2]} chars  |  Est. tokens (avg): {sum(lengths)/len(lengths)/CHARS_PER_TOKEN:.0f}")
        print(f"\n  Embed text stats:")
        print(f"    Min: {min(embed_lengths)} chars  |  Avg: {sum(embed_lengths)/len(embed_lengths):.0f} chars  |  Max: {max(embed_lengths)} chars")

        # Buckets
        buckets = {"<200": 0, "200-400": 0, "400-600": 0, "600-800": 0, "800-1200": 0, ">1200": 0}
        for l in lengths:
            if l < 200: buckets["<200"] += 1
            elif l < 400: buckets["200-400"] += 1
            elif l < 600: buckets["400-600"] += 1
            elif l < 800: buckets["600-800"] += 1
            elif l < 1200: buckets["800-1200"] += 1
            else: buckets[">1200"] += 1

        print(f"\n  Size distribution:")
        for bucket, count in buckets.items():
            pct = count / len(lengths) * 100
            bar = "#" * int(pct / 2)
            print(f"    {bucket:>10}: {count:>5} ({pct:>5.1f}%) {bar}")

    # Tenant breakdown
    national = [r for r in all_results if r.get("stats", {}).get("source_type") == "national"]
    hospital = [r for r in all_results if r.get("stats", {}).get("source_type") == "hospital"]
    print(f"\n  Tenant breakdown:")
    print(f"    National: {len(national)} docs, {sum(r['stats']['output_chunks'] for r in national)} chunks")
    if hospital:
        for r in hospital:
            s = r["stats"]
            print(f"    Hospital ({s['hospital_id']}): {s['document']}, {s['output_chunks']} chunks")


# ============================================================
# MAIN
# ============================================================
def main():
    parser = argparse.ArgumentParser(description="Heading-grouped chunking for Solara Phase 2")
    parser.add_argument("--chunk-tokens", type=int, default=DEFAULT_CHUNK_TOKENS,
                        help=f"Target chunk size in tokens (default: {DEFAULT_CHUNK_TOKENS})")
    parser.add_argument("--file", type=str, help="Chunk a single JSON file")
    parser.add_argument("--benchmark", action="store_true",
                        help="Generate all 3 chunk size variants (128, 256, 384)")
    parser.add_argument("--output-dir", type=str, default=OUTPUT_DIR, help="Output directory")
    args = parser.parse_args()

    if args.benchmark:
        print(f"\n{'='*70}")
        print(f"BENCHMARK MODE — Generating 3 chunk size variants")
        print(f"{'='*70}")

        for token_size, preset in CHUNK_PRESETS.items():
            print(f"\n\n{'#'*70}")
            print(f"# {preset['name'].upper()} ({token_size} tokens) — {preset['desc']}")
            print(f"{'#'*70}")

            results = chunk_all_documents(
                max_chars=preset["max_chars"],
                overlap_chars=preset["overlap_chars"],
                single_file=args.file,
            )

            output_dir = os.path.join(args.output_dir, preset["name"])
            save_chunks(results, output_dir, label=preset["name"])
            print_summary(results, token_size)

        # Comparison
        print(f"\n\n{'='*70}")
        print(f"BENCHMARK COMPARISON")
        print(f"{'='*70}")
        print(f"\n  {'Variant':<12} {'Tokens':>8} {'Max Chars':>10} {'Total Chunks':>14} {'Avg Chars':>10}")
        print(f"  {'-'*56}")

        for token_size, preset in CHUNK_PRESETS.items():
            results = chunk_all_documents(
                max_chars=preset["max_chars"],
                overlap_chars=preset["overlap_chars"],
                single_file=args.file,
            )
            all_chunks = [c for r in results for c in r.get("chunks", [])]
            if all_chunks:
                avg_chars = sum(len(c["text"]) for c in all_chunks) / len(all_chunks)
                print(f"  {preset['name']:<12} {token_size:>8} {preset['max_chars']:>10} {len(all_chunks):>14} {avg_chars:>9.0f}")

        print(f"\n  Next: run retrieval eval on each variant to pick the winner")

    else:
        token_size = args.chunk_tokens
        if token_size in CHUNK_PRESETS:
            preset = CHUNK_PRESETS[token_size]
            max_chars = preset["max_chars"]
            overlap_chars = preset["overlap_chars"]
        else:
            max_chars = int(token_size * CHARS_PER_TOKEN)
            overlap_chars = int(max_chars * 0.15)

        results = chunk_all_documents(
            max_chars=max_chars,
            overlap_chars=overlap_chars,
            single_file=args.file,
        )

        label = CHUNK_PRESETS.get(token_size, {}).get("name", f"{token_size}tok")
        output_path = save_chunks(results, args.output_dir, label=label)
        print_summary(results, token_size)

        print(f"\n  Output: {output_path}")
        print(f"\n  Next steps:")
        print(f"    1. python scripts/chunk_documents.py --benchmark  (compare sizes)")
        print(f"    2. python scripts/generate_embeddings.py          (embed chunks)")
        print(f"    3. docker compose up -d db                        (start PostgreSQL)")
        print(f"    4. python scripts/ingest_chunks.py                (load into DB)")


if __name__ == "__main__":
    main()