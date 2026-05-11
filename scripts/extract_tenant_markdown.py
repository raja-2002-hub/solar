"""
Convert Tenant Markdown Files to Structured JSON
==================================================

Parses hospital-specific markdown files (Peter Mac, RCH) into
the same JSON format as the PDF extractions.

No LLM needed — markdown has clear heading structure (#, ##, ###).

Usage:
    cd solara-ds-dev
    python scripts/extract_tenant_markdown.py
"""

import os
import re
import json
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

TENANT_DIR = "resources/tenants"
OUTPUT_DIR = "data/extracted"

# Tenant configuration
TENANTS = {
    "peter_mac": {
        "hospital_name": "Peter MacCallum Cancer Centre",
        "source_type": "hospital",
    },
    "rch": {
        "hospital_name": "The Royal Children's Hospital",
        "source_type": "hospital",
    },
}


def parse_markdown(filepath, hospital_id, hospital_name):
    """Parse a markdown file into structured sections."""
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()

    # Clean up Windows line endings
    content = content.replace("\r\n", "\n")

    lines = content.split("\n")
    sections = []
    current_h1 = ""
    current_h2 = ""
    current_h3 = ""
    current_content = []
    doc_title = ""

    def save_section():
        """Save accumulated content as a section."""
        if not current_content:
            return

        text = "\n".join(current_content).strip()
        if not text or len(text) < 10:
            return

        heading = current_h2 or current_h1 or doc_title
        subheading = current_h3 if current_h3 and current_h2 else None

        # Build breadcrumb
        parts = [doc_title]
        if current_h2 and current_h2 != doc_title:
            parts.append(current_h2)
        if current_h3:
            parts.append(current_h3)
        breadcrumb = " > ".join(parts)

        # Extract keywords from heading words + content key terms
        keyword_source = f"{heading} {subheading or ''} {text}"
        keywords = extract_keywords(keyword_source)

        sections.append({
            "heading": heading,
            "subheading": subheading,
            "breadcrumb": breadcrumb,
            "content": text,
            "keywords": keywords,
            "source_type": "hospital",
            "hospital_id": hospital_id,
        })

    for line in lines:
        stripped = line.strip()

        # H1
        if stripped.startswith("# ") and not stripped.startswith("## "):
            save_section()
            current_h1 = stripped[2:].strip()
            if not doc_title:
                doc_title = current_h1
            current_h2 = ""
            current_h3 = ""
            current_content = []

        # H2
        elif stripped.startswith("## "):
            save_section()
            current_h2 = stripped[3:].strip()
            current_h3 = ""
            current_content = []

        # H3
        elif stripped.startswith("### "):
            save_section()
            current_h3 = stripped[4:].strip()
            current_content = []

        # Content line
        elif stripped:
            # Skip horizontal rules
            if stripped == "---":
                continue
            current_content.append(stripped)

    # Save last section
    save_section()

    return sections, doc_title


def extract_keywords(text):
    """Extract meaningful keywords from text."""
    # Common stopwords to exclude
    stopwords = {
        'the', 'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been', 'being',
        'have', 'has', 'had', 'do', 'does', 'did', 'will', 'would', 'could',
        'should', 'may', 'might', 'shall', 'can', 'and', 'or', 'but', 'if',
        'of', 'at', 'by', 'for', 'with', 'to', 'from', 'in', 'on', 'it',
        'its', 'this', 'that', 'these', 'those', 'not', 'no', 'as', 'so',
        'than', 'too', 'very', 'just', 'also', 'your', 'you', 'they', 'them',
        'their', 'we', 'our', 'i', 'me', 'my', 'he', 'she', 'his', 'her',
        'who', 'what', 'when', 'where', 'how', 'why', 'which', 'all', 'each',
        'any', 'some', 'more', 'most', 'other', 'such', 'only', 'same',
        'about', 'up', 'out', 'into', 'over', 'after', 'before', 'between',
        'under', 'during', 'through', 'above', 'below', 'need', 'will',
        'can', 'may', 'please', 'see', 'get', 'make', 'know', 'take',
    }

    # Extract words (3+ chars)
    words = re.findall(r'\b[a-zA-Z]{3,}\b', text.lower())

    # Filter stopwords and get unique
    keywords = list(set(w for w in words if w not in stopwords))

    # Sort alphabetically
    keywords.sort()

    # Limit to most relevant (max 30)
    return keywords[:30]


def main():
    logger.info("=" * 60)
    logger.info("EXTRACT TENANT MARKDOWN → STRUCTURED JSON")
    logger.info("=" * 60)

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    all_results = []

    for tenant_id, tenant_config in TENANTS.items():
        resource_dir = os.path.join(TENANT_DIR, tenant_id, "resource")

        if not os.path.exists(resource_dir):
            logger.warning(f"  Tenant directory not found: {resource_dir}")
            continue

        md_files = sorted(Path(resource_dir).glob("*.md"))
        logger.info(f"\n  Tenant: {tenant_id} ({tenant_config['hospital_name']})")
        logger.info(f"  Files: {len(md_files)}")

        for md_file in md_files:
            logger.info(f"\n  Processing: {md_file.name}")

            sections, doc_title = parse_markdown(
                str(md_file),
                hospital_id=tenant_id,
                hospital_name=tenant_config["hospital_name"],
            )

            # Collect keywords
            all_keywords = set()
            total_content = 0
            for s in sections:
                all_keywords.update(s.get("keywords", []))
                total_content += len(s.get("content", ""))

            logger.info(f"    Title: {doc_title}")
            logger.info(f"    Sections: {len(sections)}")
            logger.info(f"    Keywords: {len(all_keywords)}")
            logger.info(f"    Content: {total_content:,} chars")

            # Save JSON
            output_name = f"{tenant_id}_{md_file.stem}.json"
            output_path = os.path.join(OUTPUT_DIR, output_name)
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(sections, f, indent=2, ensure_ascii=False)

            logger.info(f"    Saved to: {output_path}")

            all_results.append({
                "tenant": tenant_id,
                "file": md_file.name,
                "title": doc_title,
                "sections": len(sections),
                "keywords": len(all_keywords),
                "content_chars": total_content,
                "source_type": "hospital",
                "output": output_path,
            })

    # Summary
    print(f"\n{'='*60}")
    print(f"TENANT EXTRACTION SUMMARY")
    print(f"{'='*60}")
    print(f"\n  {'Tenant':<12} {'File':<35} {'Sections':>8} {'Keywords':>8}")
    print(f"  {'─'*65}")

    for r in all_results:
        print(f"  {r['tenant']:<12} {r['file'][:33]:<35} {r['sections']:>8} {r['keywords']:>8}")

    total_sections = sum(r["sections"] for r in all_results)
    total_keywords = sum(r["keywords"] for r in all_results)
    print(f"  {'─'*65}")
    print(f"  {'TOTAL':<12} {'':<35} {total_sections:>8} {total_keywords:>8}")
    print(f"\n  Output directory: {OUTPUT_DIR}/")

    # Combined summary with national data
    national_jsons = [f for f in Path(OUTPUT_DIR).glob("*.json")
                      if not f.stem.startswith("peter_mac_") and not f.stem.startswith("rch_")]
    print(f"\n  Full knowledge base:")
    print(f"    National PDFs:  {len(national_jsons)} documents (Cancer Council)")
    print(f"    Peter Mac:      {sum(1 for r in all_results if r['tenant'] == 'peter_mac')} documents")
    print(f"    RCH:            {sum(1 for r in all_results if r['tenant'] == 'rch')} documents")
    print(f"    Total:          {len(national_jsons) + len(all_results)} documents")


if __name__ == "__main__":
    main()
