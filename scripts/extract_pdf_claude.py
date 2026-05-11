"""
Extract Structured Content from PDFs using Claude Haiku 4.5 via Bedrock
========================================================================

Sends PDFs directly to Claude (no text conversion needed).
Claude reads the document layout and extracts structured JSON
with headings, content, and medical keywords.

Usage:
    cd solara-ds-dev
    pip install boto3

    # Extract one PDF (for testing)
    python scripts/extract_pdf_claude.py --file data/pdfs/understanding-immunotherapy.pdf

    # Extract all PDFs
    python scripts/extract_pdf_claude.py --all
"""

import os
import re
import sys
import json
import time
import base64
import argparse
import logging
import boto3
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ============================================================
# CONFIGURATION
# ============================================================
PDF_DIR = "data/pdfs"
OUTPUT_DIR = "data/extracted"
AWS_REGION = "ap-southeast-2"
MODEL_ARN = "arn:aws:bedrock:ap-southeast-2:233110571934:inference-profile/au.anthropic.claude-haiku-4-5-20251001-v1:0"
MAX_TOKENS = 64000

# ============================================================
# EXTRACTION PROMPT
# ============================================================
EXTRACTION_PROMPT = """Read this PDF document carefully and extract its complete structure.

Output ONLY a valid JSON array. No explanation before or after. Just pure JSON.

For each section in the document, output:

{
  "heading": "the main heading this content falls under",
  "subheading": null if no subheading, or "the subheading text",
  "breadcrumb": "Document Title > Heading > Subheading",
  "content": "the EXACT paragraph text from the document - do not summarise, include every sentence",
  "keywords": ["medical", "terms", "drug", "names", "from", "heading", "and", "content"]
}

Rules:
1. Include EVERY content section of the document - do not skip any content
2. Copy the EXACT text - do not rewrite or summarise
3. Keywords should include: heading words, medical terms, drug names, treatment names, side effects
4. SKIP these sections entirely - do NOT extract them:
   - Table of contents
   - Publication details and acknowledgements
   - Copyright notices and page numbers
   - Glossary and dictionary definitions
   - Index
   - "How you can help" donation sections
5. If a section is longer than 500 words, split it into multiple entries with the same heading
6. Keep the heading hierarchy - subheadings inherit their parent heading
7. For lists and bullet points, include them in the content as-is
8. Do NOT repeat any content - each section should appear only once
9. Make sure the JSON array is properly closed with ]
10. Do NOT include diagram labels or image captions as content sections
11. Include the page number where each section starts, e.g. "page": 5

Output the JSON array now."""


# ============================================================
# EXTRACT ONE PDF
# ============================================================
def extract_pdf(pdf_path, client):
    """Send PDF directly to Claude and get structured JSON."""
    pdf_name = Path(pdf_path).stem
    output_path = os.path.join(OUTPUT_DIR, f"{pdf_name}.json")

    logger.info(f"\n{'='*60}")
    logger.info(f"Processing: {pdf_name}")
    logger.info(f"{'='*60}")

    # Read PDF as base64
    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()
    pdf_base64 = base64.standard_b64encode(pdf_bytes).decode("utf-8")
    pdf_size_kb = len(pdf_bytes) / 1024

    logger.info(f"  PDF size: {pdf_size_kb:.0f} KB")

    # Send to Claude with PDF as document
    t0 = time.time()
    try:
        response = client.invoke_model(
            modelId=MODEL_ARN,
            contentType="application/json",
            body=json.dumps({
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": MAX_TOKENS,
                "temperature": 0.0,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "document",
                                "source": {
                                    "type": "base64",
                                    "media_type": "application/pdf",
                                    "data": pdf_base64,
                                },
                            },
                            {
                                "type": "text",
                                "text": EXTRACTION_PROMPT,
                            }
                        ]
                    }
                ]
            })
        )
    except Exception as e:
        logger.error(f"  API call failed: {e}")
        return None

    elapsed = time.time() - t0
    result = json.loads(response["body"].read())

    # Extract text from response
    raw_text = result.get("content", [{}])[0].get("text", "")
    tokens_in = result.get("usage", {}).get("input_tokens", 0)
    tokens_out = result.get("usage", {}).get("output_tokens", 0)

    logger.info(f"  Response in {elapsed:.1f}s")
    logger.info(f"  Tokens: {tokens_in} in, {tokens_out} out")

    # Parse JSON from response
    sections = parse_json_response(raw_text)

    if not sections:
        logger.error(f"  Failed to parse JSON from response")
        # Save raw response for debugging
        debug_path = os.path.join(OUTPUT_DIR, f"{pdf_name}_raw.txt")
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        with open(debug_path, "w", encoding="utf-8") as f:
            f.write(raw_text)
        logger.info(f"  Raw response saved to: {debug_path}")
        return None

    # Add breadcrumbs if missing
    doc_title = pdf_name.replace("-", " ").replace("_", " ").title()
    for s in sections:
        if "breadcrumb" not in s or not s["breadcrumb"]:
            heading = s.get("heading", "")
            subheading = s.get("subheading", "")
            if subheading:
                s["breadcrumb"] = f"{doc_title} > {heading} > {subheading}"
            else:
                s["breadcrumb"] = f"{doc_title} > {heading}"

    # Collect stats
    all_keywords = set()
    total_content = 0
    for s in sections:
        all_keywords.update(s.get("keywords", []))
        total_content += len(s.get("content", ""))

    logger.info(f"  Sections: {len(sections)}")
    logger.info(f"  Keywords: {len(all_keywords)}")
    logger.info(f"  Content: {total_content:,} chars")

    # Calculate cost
    input_cost = (tokens_in / 1_000_000) * 0.80  # Haiku 4.5 pricing
    output_cost = (tokens_out / 1_000_000) * 4.00
    total_cost = input_cost + output_cost
    logger.info(f"  Cost: ${total_cost:.4f}")

    # Save
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(sections, f, indent=2, ensure_ascii=False)
    logger.info(f"  Saved to: {output_path}")

    return {
        "pdf": pdf_name,
        "size_kb": pdf_size_kb,
        "sections": len(sections),
        "keywords": len(all_keywords),
        "content_chars": total_content,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost": total_cost,
        "time_s": elapsed,
        "output_path": output_path,
    }


def parse_json_response(raw_text):
    """Parse JSON from Claude response with robust error recovery."""
    text = raw_text.strip()

    # Remove markdown code blocks
    if text.startswith("```json"):
        text = text[7:]
    if text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()

    # Try direct parse
    try:
        result = json.loads(text)
        if isinstance(result, list):
            return result
        if isinstance(result, dict) and "sections" in result:
            return result["sections"]
        if isinstance(result, dict):
            return [result]
    except json.JSONDecodeError:
        pass

    # Find JSON array
    start = text.find("[")
    if start == -1:
        return []

    # Try to find proper end
    end = text.rfind("]")
    if end != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            pass

    # ============================================================
    # TRUNCATED JSON RECOVERY
    # Find the last complete JSON object before corruption
    # ============================================================
    json_text = text[start:]

    last_good = 0
    brace_depth = 0
    bracket_depth = 0
    in_string = False
    escape_next = False

    for i, ch in enumerate(json_text):
        if escape_next:
            escape_next = False
            continue
        if ch == '\\':
            escape_next = True
            continue
        if ch == '"' and not escape_next:
            in_string = not in_string
            continue
        if in_string:
            continue
        if ch == '{':
            brace_depth += 1
        elif ch == '}':
            brace_depth -= 1
            if brace_depth == 0 and bracket_depth == 1:
                last_good = i + 1
        elif ch == '[':
            bracket_depth += 1
        elif ch == ']':
            bracket_depth -= 1

    if last_good > 0:
        truncated = json_text[:last_good] + "]"
        try:
            result = json.loads(truncated)
            if isinstance(result, list):
                logger.warning(f"  Recovered {len(result)} sections from truncated JSON")
                return result
        except json.JSONDecodeError:
            pass

    # ============================================================
    # LAST RESORT — extract individual JSON objects with regex
    # ============================================================
    sections = []
    obj_pattern = re.compile(
        r'\{\s*"heading"\s*:\s*"[^"]*".*?"content"\s*:\s*".*?".*?\}',
        re.DOTALL
    )

    for match in obj_pattern.finditer(json_text):
        try:
            obj_text = match.group()
            obj_text = re.sub(r',\s*\}', '}', obj_text)
            obj = json.loads(obj_text)
            if isinstance(obj, dict) and "heading" in obj and "content" in obj:
                sections.append(obj)
        except json.JSONDecodeError:
            continue

    if sections:
        logger.warning(f"  Recovered {len(sections)} sections using regex extraction")
        return sections

    return []


# ============================================================
# MAIN
# ============================================================
def main():
    parser = argparse.ArgumentParser(description="Extract structured content from PDFs using Claude Haiku 4.5")
    parser.add_argument("--file", type=str, help="Extract a single PDF")
    parser.add_argument("--all", action="store_true", help="Extract all PDFs in data/pdfs/")
    args = parser.parse_args()

    if not args.file and not args.all:
        print("Usage:")
        print("  python scripts/extract_pdf_claude.py --file data/pdfs/understanding-immunotherapy.pdf")
        print("  python scripts/extract_pdf_claude.py --all")
        sys.exit(1)

    from botocore.config import Config
    client = boto3.client(
        "bedrock-runtime",
        region_name=AWS_REGION,
        config=Config(read_timeout=600)
    )
    logger.info(f"Bedrock client ready (region: {AWS_REGION})")
    logger.info(f"Model: Claude Haiku 4.5 via inference profile")

    results = []

    if args.file:
        if not os.path.exists(args.file):
            print(f"ERROR: File not found: {args.file}")
            sys.exit(1)
        result = extract_pdf(args.file, client)
        if result:
            results.append(result)

    elif args.all:
        if not os.path.exists(PDF_DIR):
            print(f"ERROR: PDF directory not found: {PDF_DIR}")
            sys.exit(1)

        pdf_files = sorted(Path(PDF_DIR).glob("*.pdf"))
        logger.info(f"Found {len(pdf_files)} PDFs in {PDF_DIR}")

        for i, pdf_file in enumerate(pdf_files):
            result = extract_pdf(str(pdf_file), client)
            if result:
                results.append(result)
            # Rate limiting
            if i < len(pdf_files) - 1:
                time.sleep(2)

    # Summary
    if results:
        total_cost = sum(r["cost"] for r in results)
        total_sections = sum(r["sections"] for r in results)
        total_keywords = sum(r["keywords"] for r in results)

        print(f"\n{'='*60}")
        print(f"EXTRACTION SUMMARY")
        print(f"{'='*60}")
        print(f"\n  {'PDF':<45} {'Sections':>8} {'Keywords':>8} {'Cost':>8}")
        print(f"  {'─'*70}")
        for r in results:
            print(f"  {r['pdf'][:43]:<45} {r['sections']:>8} {r['keywords']:>8} ${r['cost']:>6.4f}")
        print(f"  {'─'*70}")
        print(f"  {'TOTAL':<45} {total_sections:>8} {total_keywords:>8} ${total_cost:>6.4f}")
        print(f"\n  Output directory: {OUTPUT_DIR}/")
        print(f"\n  Next step: python scripts/validate_extraction.py --pdf <pdf> --json <json>")


if __name__ == "__main__":
    main()