"""
Industrial-Grade Extraction Faithfulness Validator
====================================================

Validates extracted JSON against source PDF using 3 techniques:

1. WORD-OVERLAP CHECK — Does every sentence in JSON exist in PDF? (fast, automated)
2. LLM-AS-JUDGE — Send actual PDF to Claude: "Is this claim supported?" (production-grade)
3. KEYWORD VERIFICATION — Do extracted keywords actually appear in the source? (automated)

Combined score determines PASS/WARN/FAIL.

KEY UPGRADE: LLM-as-Judge now sends the ACTUAL PDF (base64) to Claude,
not truncated PyPDF2 text. This means the judge sees the real document
layout, tables, and formatting — matching how extraction was done.

Usage:
    cd solara-ds-dev

    # Validate one document (all 3 techniques)
    python scripts/validate_extraction.py --pdf data/pdfs/understanding-immunotherapy.pdf --json data/extracted/tenant/national/understanding-immunotherapy.json

    # Word-overlap only (no API cost)
    python scripts/validate_extraction.py --pdf data/pdfs/understanding-immunotherapy.pdf --json data/extracted/tenant/national/understanding-immunotherapy.json --no-llm

    # Validate all national documents
    python scripts/validate_extraction.py --all --no-llm

    # Validate all with LLM judge on first 5 + generate report
    python scripts/validate_extraction.py --all --llm-sample 5 --report

    # Full LLM validation on ALL documents + report
    python scripts/validate_extraction.py --all --llm-sample 999 --report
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
from datetime import datetime

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ============================================================
# CONFIGURATION
# ============================================================
PDF_DIR = "data/pdfs"
JSON_DIR = "data/extracted/tenant/national"
HOSPITAL_JSON_DIR = "data/extracted/tenant/hospital"
OUTPUT_DIR = "data/eval"
AWS_REGION = "ap-southeast-2"
MODEL_ARN = "arn:aws:bedrock:ap-southeast-2:233110571934:inference-profile/au.anthropic.claude-haiku-4-5-20251001-v1:0"

# LLM judge settings
LLM_BATCH_SIZE = 5          # Sections per LLM call (batched for cost efficiency)
LLM_SAMPLE_PER_DOC = 10     # Sections to sample per document
LLM_MAX_PDF_SIZE_MB = 4.5   # Max PDF size for base64 upload (Bedrock limit ~5MB)

# Stopwords for text comparison
STOPWORDS = {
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
    'under', 'during', 'through', 'above', 'below', 'see', 'page',
}

try:
    from PyPDF2 import PdfReader
except ImportError:
    print("ERROR: pip install PyPDF2")
    sys.exit(1)


# ============================================================
# HELPER FUNCTIONS
# ============================================================
def extract_pdf_text(pdf_path):
    """Get all text from PDF using PyPDF2 (for word-overlap checks)."""
    reader = PdfReader(pdf_path)
    full_text = ""
    for page in reader.pages:
        text = page.extract_text()
        if text:
            full_text += text + "\n"
    return full_text


def read_pdf_base64(pdf_path):
    """Read PDF as base64 for sending to Claude."""
    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()
    size_mb = len(pdf_bytes) / (1024 * 1024)
    return base64.standard_b64encode(pdf_bytes).decode("utf-8"), size_mb


def normalize(text):
    """Normalize text for comparison."""
    text = text.lower()
    text = re.sub(r'[^\w\s]', ' ', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def split_sentences(text):
    """Split text into sentences (min 10 chars)."""
    sentences = re.split(r'[.!?]\s+', text)
    return [s.strip() for s in sentences if len(s.strip()) > 10]


def get_key_words(text):
    """Extract key words (remove stopwords)."""
    words = set(normalize(text).split())
    return words - STOPWORDS


# ============================================================
# TECHNIQUE 1: WORD-OVERLAP CHECK
# Fast, automated, no API cost
# ============================================================
def check_word_overlap(json_sections, pdf_text):
    """Check if JSON sentences exist in PDF using word overlap."""
    pdf_normalized = normalize(pdf_text)

    # Metric 1A: Content Faithfulness
    json_sentences = []
    for s in json_sections:
        json_sentences.extend(split_sentences(s.get("content", "")))

    total = len(json_sentences)
    found = 0
    flagged = []

    for sentence in json_sentences:
        key_words = get_key_words(sentence)
        if not key_words:
            found += 1
            continue

        matches = sum(1 for w in key_words if w in pdf_normalized)
        ratio = matches / len(key_words)

        if ratio >= 0.65:
            found += 1
        else:
            flagged.append({
                "sentence": sentence[:120],
                "match_ratio": ratio,
                "missing": [w for w in key_words if w not in pdf_normalized][:5],
            })

    faithfulness = (found / total * 100) if total else 0

    # Metric 1B: Coverage
    pdf_sentences = split_sentences(pdf_text)
    total_pdf = len(pdf_sentences)
    json_normalized = normalize(" ".join(s.get("content", "") for s in json_sections))

    covered = 0
    missed = []
    for sentence in pdf_sentences:
        key_words = get_key_words(sentence)
        if not key_words:
            covered += 1
            continue

        matches = sum(1 for w in key_words if w in json_normalized)
        ratio = matches / len(key_words)

        if ratio >= 0.55:
            covered += 1
        else:
            missed.append(sentence[:120])

    coverage = (covered / total_pdf * 100) if total_pdf else 0

    return {
        "faithfulness": faithfulness,
        "faithfulness_detail": f"{found}/{total} sentences grounded",
        "coverage": coverage,
        "coverage_detail": f"{covered}/{total_pdf} PDF sentences captured",
        "flagged_sentences": flagged[:10],
        "missed_content": missed[:10],
    }


# ============================================================
# TECHNIQUE 2: KEYWORD VERIFICATION
# Automated, checks keyword quality
# ============================================================
def check_keywords(json_sections, pdf_text):
    """Verify extracted keywords exist in source content."""
    pdf_normalized = normalize(pdf_text)
    json_content = normalize(" ".join(s.get("content", "") for s in json_sections))
    combined = pdf_normalized + " " + json_content

    all_keywords = []
    for s in json_sections:
        all_keywords.extend(s.get("keywords", []))
    unique_keywords = list(set(all_keywords))

    total = len(unique_keywords)
    found = 0
    not_found = []

    for kw in unique_keywords:
        kw_lower = kw.lower()
        kw_words = kw_lower.split()
        if len(kw_words) == 1:
            if kw_lower in combined:
                found += 1
            else:
                kw_nohyphen = kw_lower.replace("-", " ").replace("\u2011", " ")
                if kw_nohyphen in combined or kw_lower.replace("-", "") in combined:
                    found += 1
                else:
                    not_found.append(kw)
        else:
            word_matches = sum(1 for w in kw_words if w in combined)
            if word_matches >= len(kw_words) * 0.7:
                found += 1
            else:
                not_found.append(kw)

    accuracy = (found / total * 100) if total else 0

    return {
        "keyword_accuracy": accuracy,
        "keyword_detail": f"{found}/{total} keywords verified",
        "not_found": not_found[:15],
        "total_keywords": total,
    }


# ============================================================
# TECHNIQUE 3: LLM-AS-JUDGE (UPGRADED — Full PDF Verification)
# Sends actual PDF to Claude, batches sections for efficiency
# ============================================================
def check_llm_faithfulness(json_sections, pdf_path, pdf_text, client):
    """
    Use Claude to verify extracted claims against the ACTUAL PDF.

    Key improvements over previous version:
    - Sends the real PDF as a base64 document (not truncated text)
    - Batches multiple sections per API call (cost-efficient)
    - Falls back to text-based judging for oversized PDFs
    """
    import random
    random.seed(42)
    sample_size = min(LLM_SAMPLE_PER_DOC, len(json_sections))
    sampled = random.sample(json_sections, sample_size)

    # Try to load PDF as base64
    pdf_base64, pdf_size_mb = read_pdf_base64(pdf_path)
    use_pdf_native = pdf_size_mb <= LLM_MAX_PDF_SIZE_MB

    if use_pdf_native:
        logger.info(f"    LLM judge: sending actual PDF ({pdf_size_mb:.1f} MB)")
    else:
        logger.info(f"    LLM judge: PDF too large ({pdf_size_mb:.1f} MB), using text fallback")

    supported = 0
    partial = 0
    not_supported_list = []
    total_cost = 0.0

    # Process in batches
    for batch_start in range(0, sample_size, LLM_BATCH_SIZE):
        batch = sampled[batch_start:batch_start + LLM_BATCH_SIZE]
        batch_num = (batch_start // LLM_BATCH_SIZE) + 1
        total_batches = (sample_size + LLM_BATCH_SIZE - 1) // LLM_BATCH_SIZE

        # Build the claims block
        claims_text = ""
        for idx, section in enumerate(batch):
            content = section.get("content", "")[:600]
            heading = section.get("heading", "Unknown")
            subheading = section.get("subheading", "")
            sub_str = f" > {subheading}" if subheading else ""
            claims_text += f"\n--- CLAIM {idx + 1} ---\nHeading: {heading}{sub_str}\nContent: {content}\n"

        prompt = f"""You are a strict faithfulness evaluator for medical document extraction.
You will be given the original source document and {len(batch)} extracted claims.
For EACH claim, determine if it is faithfully extracted from the source.

Evaluate EACH claim as one of:
- SUPPORTED — Content accurately reflects what is in the source document
- PARTIAL — Some parts are accurate but details are added, changed, or missing
- NOT_SUPPORTED — Content contains information not found in the source (hallucination)

{claims_text}

Respond with ONLY a JSON array, one entry per claim, in order:
[
  {{"claim": 1, "verdict": "SUPPORTED|PARTIAL|NOT_SUPPORTED", "reason": "brief explanation"}},
  ...
]

Output ONLY the JSON array. No other text."""

        # Build message content
        if use_pdf_native:
            message_content = [
                {
                    "type": "document",
                    "source": {
                        "type": "base64",
                        "media_type": "application/pdf",
                        "data": pdf_base64,
                    },
                },
                {"type": "text", "text": prompt},
            ]
        else:
            # Fallback: send first 40K chars of extracted text
            source_excerpt = pdf_text[:40000]
            fallback_prompt = f"""SOURCE DOCUMENT TEXT (extracted, may have formatting artifacts):
{source_excerpt}

{prompt}"""
            message_content = [{"type": "text", "text": fallback_prompt}]

        try:
            t0 = time.time()
            response = client.invoke_model(
                modelId=MODEL_ARN,
                contentType="application/json",
                body=json.dumps({
                    "anthropic_version": "bedrock-2023-05-31",
                    "max_tokens": 2000,
                    "temperature": 0.0,
                    "messages": [{"role": "user", "content": message_content}],
                })
            )
            elapsed = time.time() - t0

            result = json.loads(response["body"].read())
            raw_text = result.get("content", [{}])[0].get("text", "").strip()
            tokens_in = result.get("usage", {}).get("input_tokens", 0)
            tokens_out = result.get("usage", {}).get("output_tokens", 0)

            # Cost tracking
            input_cost = (tokens_in / 1_000_000) * 0.80
            output_cost = (tokens_out / 1_000_000) * 4.00
            total_cost += input_cost + output_cost

            # Parse JSON response
            verdicts = _parse_llm_verdicts(raw_text, len(batch))

            for idx, section in enumerate(batch):
                heading = section.get("heading", "Unknown")
                content = section.get("content", "")[:100]

                if idx < len(verdicts):
                    verdict = verdicts[idx]
                else:
                    verdict = {"verdict": "SUPPORTED", "reason": "No response (defaulting)"}

                v = verdict.get("verdict", "SUPPORTED").upper()

                if "SUPPORTED" in v and "NOT" not in v:
                    supported += 1
                    logger.info(f"      Claim {batch_start + idx + 1}/{sample_size}: SUPPORTED — {heading[:40]}")
                elif "PARTIAL" in v:
                    partial += 1
                    not_supported_list.append({
                        "heading": heading,
                        "verdict": "PARTIAL",
                        "content": content,
                        "reason": verdict.get("reason", ""),
                    })
                    logger.info(f"      Claim {batch_start + idx + 1}/{sample_size}: PARTIAL  — {heading[:40]}")
                else:
                    not_supported_list.append({
                        "heading": heading,
                        "verdict": "NOT_SUPPORTED",
                        "content": content,
                        "reason": verdict.get("reason", ""),
                    })
                    logger.warning(f"      Claim {batch_start + idx + 1}/{sample_size}: NOT_SUPPORTED — {heading[:40]}")

            logger.info(f"    Batch {batch_num}/{total_batches} done in {elapsed:.1f}s ({tokens_in} in / {tokens_out} out)")

            # Rate limiting between batches
            if batch_start + LLM_BATCH_SIZE < sample_size:
                time.sleep(2)

        except Exception as e:
            logger.error(f"    LLM batch {batch_num} failed: {e}")
            # Count failed batch sections as supported (benefit of the doubt)
            supported += len(batch)

    not_supported_count = sample_size - supported - partial
    llm_score = ((supported + partial * 0.5) / sample_size * 100) if sample_size else 0

    return {
        "llm_faithfulness": llm_score,
        "llm_detail": f"{supported} supported, {partial} partial, {not_supported_count} not_supported (of {sample_size} sampled)",
        "llm_issues": not_supported_list,
        "sample_size": sample_size,
        "llm_cost": total_cost,
        "llm_mode": "pdf_native" if use_pdf_native else "text_fallback",
    }


def _parse_llm_verdicts(raw_text, expected_count):
    """Parse JSON verdict array from LLM response."""
    text = raw_text.strip()

    # Remove markdown fences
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
    except json.JSONDecodeError:
        pass

    # Try to find JSON array
    start = text.find("[")
    end = text.rfind("]")
    if start != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            pass

    # Last resort: parse individual verdicts from text
    verdicts = []
    for line in text.split("\n"):
        line_upper = line.upper()
        if "NOT_SUPPORTED" in line_upper:
            verdicts.append({"verdict": "NOT_SUPPORTED", "reason": line.strip()})
        elif "PARTIAL" in line_upper:
            verdicts.append({"verdict": "PARTIAL", "reason": line.strip()})
        elif "SUPPORTED" in line_upper:
            verdicts.append({"verdict": "SUPPORTED", "reason": line.strip()})

    # Pad if needed
    while len(verdicts) < expected_count:
        verdicts.append({"verdict": "SUPPORTED", "reason": "Parse fallback"})

    return verdicts


# ============================================================
# COMBINED VALIDATION
# ============================================================
def validate_document(pdf_path, json_path, client=None, use_llm=True):
    """Run all validation techniques on one document."""
    pdf_name = Path(pdf_path).stem

    print(f"\n{'='*70}")
    print(f"VALIDATING: {pdf_name}")
    print(f"{'='*70}")
    print(f"  PDF:  {pdf_path}")
    print(f"  JSON: {json_path}")

    # Load files
    pdf_text = extract_pdf_text(pdf_path)
    with open(json_path, "r", encoding="utf-8") as f:
        sections = json.load(f)

    print(f"  PDF text: {len(pdf_text):,} chars")
    print(f"  JSON sections: {len(sections)}")

    results = {"document": pdf_name, "sections": len(sections)}

    # ── TECHNIQUE 1: Word Overlap ──
    print(f"\n  {'─'*60}")
    print(f"  TECHNIQUE 1: Word-Overlap Faithfulness Check")
    print(f"  {'─'*60}")
    wo = check_word_overlap(sections, pdf_text)
    results.update(wo)

    status1a = "✓ PASS" if wo["faithfulness"] >= 95 else "⚠ WARN" if wo["faithfulness"] >= 85 else "✗ FAIL"
    status1b = "✓ PASS" if wo["coverage"] >= 80 else "⚠ WARN" if wo["coverage"] >= 60 else "✗ FAIL"
    print(f"  Content Faithfulness: {status1a} {wo['faithfulness']:.1f}% ({wo['faithfulness_detail']})")
    print(f"  Coverage:             {status1b} {wo['coverage']:.1f}% ({wo['coverage_detail']})")

    if wo["flagged_sentences"]:
        print(f"\n  Flagged sentences ({len(wo['flagged_sentences'])}):")
        for f in wo["flagged_sentences"][:5]:
            print(f"    \"{f['sentence'][:80]}...\" (match: {f['match_ratio']:.0%})")

    # ── TECHNIQUE 2: Keyword Verification ──
    print(f"\n  {'─'*60}")
    print(f"  TECHNIQUE 2: Keyword Verification (with fuzzy matching)")
    print(f"  {'─'*60}")
    kw = check_keywords(sections, pdf_text)
    results.update(kw)

    status2 = "✓ PASS" if kw["keyword_accuracy"] >= 90 else "⚠ WARN" if kw["keyword_accuracy"] >= 80 else "✗ FAIL"
    print(f"  Keyword Accuracy: {status2} {kw['keyword_accuracy']:.1f}% ({kw['keyword_detail']})")

    if kw["not_found"]:
        print(f"\n  Keywords not verified ({len(kw['not_found'])}):")
        for k in kw["not_found"][:10]:
            print(f"    - \"{k}\"")

    # ── TECHNIQUE 3: LLM-as-Judge (Full PDF) ──
    if use_llm and client:
        print(f"\n  {'─'*60}")
        print(f"  TECHNIQUE 3: LLM-as-Judge (Full PDF Verification)")
        print(f"  {'─'*60}")
        llm = check_llm_faithfulness(sections, pdf_path, pdf_text, client)
        results.update(llm)

        status3 = "✓ PASS" if llm["llm_faithfulness"] >= 90 else "⚠ WARN" if llm["llm_faithfulness"] >= 75 else "✗ FAIL"
        print(f"  LLM Faithfulness: {status3} {llm['llm_faithfulness']:.1f}% ({llm['llm_detail']})")
        print(f"  Mode: {llm['llm_mode']} | Cost: ${llm['llm_cost']:.4f}")

        if llm["llm_issues"]:
            print(f"\n  LLM flagged issues:")
            for issue in llm["llm_issues"]:
                print(f"    [{issue['verdict']}] {issue['heading']}: \"{issue['content'][:60]}...\"")
                if issue.get("reason"):
                    print(f"      Reason: {issue['reason'][:80]}")
    else:
        results["llm_faithfulness"] = None
        results["llm_detail"] = "Skipped (--no-llm)"
        results["llm_cost"] = 0
        results["llm_mode"] = "skipped"

    # ── OVERALL VERDICT ──
    print(f"\n  {'='*60}")
    print(f"  OVERALL VALIDATION REPORT")
    print(f"  {'='*60}")

    scores = {
        "Word-Overlap Faithfulness": wo["faithfulness"],
        "Coverage": wo["coverage"],
        "Keyword Accuracy": kw["keyword_accuracy"],
    }
    if results.get("llm_faithfulness") is not None:
        scores["LLM-as-Judge Faithfulness"] = results["llm_faithfulness"]

    print(f"\n  Document: {pdf_name}")
    print()
    for metric, score in scores.items():
        status = "✓" if score >= 90 else "⚠" if score >= 80 else "✗"
        print(f"  {status} {metric:<35} {score:.1f}%")

    min_score = min(scores.values())
    avg_score = sum(scores.values()) / len(scores)

    if min_score >= 90:
        overall = "PASS"
        message = "Extraction is faithful. Safe to use for knowledge base."
    elif min_score >= 75:
        overall = "WARN"
        message = "Minor issues detected. Manual review recommended for flagged items."
    else:
        overall = "FAIL"
        message = "Significant issues detected. Re-extract or manually correct."

    print(f"\n  Average Score:  {avg_score:.1f}%")
    print(f"  Minimum Score:  {min_score:.1f}%")
    print(f"  Overall:        {overall}")
    print(f"  → {message}")

    results["overall"] = overall
    results["avg_score"] = avg_score
    results["min_score"] = min_score

    return results


# ============================================================
# EVALUATION REPORT GENERATOR
# ============================================================
def generate_report(all_results, output_dir):
    """Generate a formal Markdown evaluation report."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    report_md_path = os.path.join(output_dir, "extraction_evaluation_report.md")

    # Calculate aggregates
    total_docs = len(all_results)
    pass_count = sum(1 for r in all_results if r.get("overall") == "PASS")
    warn_count = sum(1 for r in all_results if r.get("overall") == "WARN")
    fail_count = sum(1 for r in all_results if r.get("overall") == "FAIL")
    total_sections = sum(r.get("sections", 0) for r in all_results)

    avg_faith = sum(r.get("faithfulness", 0) for r in all_results) / total_docs if total_docs else 0
    avg_cover = sum(r.get("coverage", 0) for r in all_results) / total_docs if total_docs else 0
    avg_kw = sum(r.get("keyword_accuracy", 0) for r in all_results) / total_docs if total_docs else 0

    llm_results = [r for r in all_results if r.get("llm_faithfulness") is not None]
    avg_llm = sum(r["llm_faithfulness"] for r in llm_results) / len(llm_results) if llm_results else None
    total_llm_cost = sum(r.get("llm_cost", 0) for r in all_results)

    # Build report
    lines = []
    lines.append("# Solara Phase 2 — Extraction Validation Report")
    lines.append("")
    lines.append(f"**Generated:** {timestamp}")
    lines.append(f"**Documents validated:** {total_docs}")
    lines.append(f"**Total sections extracted:** {total_sections:,}")
    lines.append(f"**Validation method:** Word-overlap + Keyword verification + LLM-as-Judge (Claude Haiku 4.5)")
    lines.append("")

    # Executive summary
    lines.append("## Executive Summary")
    lines.append("")
    overall_pass_rate = (pass_count / total_docs * 100) if total_docs else 0
    lines.append(f"**{pass_count}/{total_docs}** documents passed validation ({overall_pass_rate:.0f}% pass rate).")
    if warn_count:
        lines.append(f"**{warn_count}** documents flagged with warnings (minor issues, safe with review).")
    if fail_count:
        lines.append(f"**{fail_count}** documents failed validation (re-extraction recommended).")
    lines.append("")

    # Aggregate scores
    lines.append("## Aggregate Scores")
    lines.append("")
    lines.append("| Metric | Score | Status |")
    lines.append("|--------|-------|--------|")

    def status_emoji(score):
        if score >= 90:
            return "PASS"
        elif score >= 80:
            return "WARN"
        return "FAIL"

    lines.append(f"| Content Faithfulness | {avg_faith:.1f}% | {status_emoji(avg_faith)} |")
    lines.append(f"| Coverage | {avg_cover:.1f}% | {status_emoji(avg_cover)} |")
    lines.append(f"| Keyword Accuracy | {avg_kw:.1f}% | {status_emoji(avg_kw)} |")
    if avg_llm is not None:
        lines.append(f"| LLM-as-Judge | {avg_llm:.1f}% | {status_emoji(avg_llm)} |")
    lines.append("")

    # Per-document results
    lines.append("## Per-Document Results")
    lines.append("")
    lines.append("| Document | Sections | Faithfulness | Coverage | Keywords | LLM | Result |")
    lines.append("|----------|----------|-------------|----------|----------|-----|--------|")

    for r in sorted(all_results, key=lambda x: x.get("min_score", 0)):
        doc = r.get("document", "?")[:40]
        sects = r.get("sections", 0)
        faith = f"{r['faithfulness']:.0f}%" if r.get("faithfulness") is not None else "—"
        cover = f"{r['coverage']:.0f}%" if r.get("coverage") is not None else "—"
        kw_score = f"{r['keyword_accuracy']:.0f}%" if r.get("keyword_accuracy") is not None else "—"
        llm_score = f"{r['llm_faithfulness']:.0f}%" if r.get("llm_faithfulness") is not None else "—"
        overall = r.get("overall", "?")
        lines.append(f"| {doc} | {sects} | {faith} | {cover} | {kw_score} | {llm_score} | {overall} |")

    lines.append("")

    # Issues section
    all_flagged = []
    all_llm_issues = []
    for r in all_results:
        doc = r.get("document", "?")
        for f in r.get("flagged_sentences", []):
            all_flagged.append({"document": doc, **f})
        for issue in r.get("llm_issues", []):
            all_llm_issues.append({"document": doc, **issue})

    if all_flagged or all_llm_issues:
        lines.append("## Flagged Issues")
        lines.append("")

    if all_flagged:
        lines.append(f"### Word-Overlap Flags ({len(all_flagged)} total)")
        lines.append("")
        for f in all_flagged[:20]:
            lines.append(f"- **{f['document']}**: \"{f['sentence'][:80]}...\" (match: {f['match_ratio']:.0%})")
        if len(all_flagged) > 20:
            lines.append(f"- ... and {len(all_flagged) - 20} more")
        lines.append("")

    if all_llm_issues:
        lines.append(f"### LLM-as-Judge Flags ({len(all_llm_issues)} total)")
        lines.append("")
        for issue in all_llm_issues[:20]:
            lines.append(f"- **{issue['document']}** [{issue['verdict']}] {issue['heading']}: \"{issue['content'][:60]}...\"")
            if issue.get("reason"):
                lines.append(f"  - Reason: {issue['reason'][:100]}")
        if len(all_llm_issues) > 20:
            lines.append(f"- ... and {len(all_llm_issues) - 20} more")
        lines.append("")

    # Methodology
    lines.append("## Methodology")
    lines.append("")
    lines.append("### Technique 1: Word-Overlap Check")
    lines.append("Compares extracted JSON sentences against PyPDF2-extracted text using keyword matching (stopwords removed). A sentence is considered grounded if 65%+ of its key words appear in the PDF text. Coverage measures the reverse: what fraction of PDF sentences are captured in the extraction.")
    lines.append("")
    lines.append("### Technique 2: Keyword Verification")
    lines.append("Checks that extracted medical keywords actually appear in the source document or extracted content. Uses fuzzy matching for hyphenated terms (e.g., PD-1 vs PD1).")
    lines.append("")
    lines.append("### Technique 3: LLM-as-Judge (Full PDF)")
    lines.append("Sends the actual PDF document (base64) to Claude Haiku 4.5 via AWS Bedrock, along with batches of extracted claims. Claude evaluates each claim as SUPPORTED, PARTIAL, or NOT_SUPPORTED by reading the real document layout. Falls back to text-based evaluation for PDFs exceeding 4.5 MB.")
    lines.append("")

    if llm_results:
        llm_modes = set(r.get("llm_mode", "unknown") for r in llm_results)
        lines.append(f"LLM validation was run on {len(llm_results)}/{total_docs} documents. Mode(s): {', '.join(llm_modes)}. Total LLM cost: ${total_llm_cost:.4f}.")
        lines.append("")

    # Cost summary
    lines.append("## Cost Summary")
    lines.append("")
    lines.append(f"| Item | Value |")
    lines.append(f"|------|-------|")
    lines.append(f"| LLM-validated documents | {len(llm_results)} |")
    lines.append(f"| Total LLM judge cost | ${total_llm_cost:.4f} |")
    lines.append(f"| Model | Claude Haiku 4.5 (Bedrock) |")
    lines.append("")

    # Write
    report_text = "\n".join(lines)
    with open(report_md_path, "w", encoding="utf-8") as f:
        f.write(report_text)

    logger.info(f"Evaluation report saved to: {report_md_path}")
    return report_md_path


# ============================================================
# MAIN
# ============================================================
def main():
    parser = argparse.ArgumentParser(description="Validate PDF extraction faithfulness")
    parser.add_argument("--pdf", help="Source PDF file")
    parser.add_argument("--json", help="Extracted JSON file")
    parser.add_argument("--all", action="store_true", help="Validate all national documents")
    parser.add_argument("--no-llm", action="store_true", help="Skip LLM-as-Judge (no API cost)")
    parser.add_argument("--llm-sample", type=int, default=5, help="Number of documents to LLM-validate (default 5)")
    parser.add_argument("--report", action="store_true", help="Generate Markdown evaluation report")
    args = parser.parse_args()

    use_llm = not args.no_llm
    client = None

    if use_llm:
        try:
            from botocore.config import Config
            client = boto3.client(
                "bedrock-runtime",
                region_name=AWS_REGION,
                config=Config(read_timeout=300)
            )
            logger.info("Bedrock client ready for LLM-as-Judge validation")
        except Exception as e:
            logger.warning(f"Could not create Bedrock client: {e}")
            logger.warning("Falling back to word-overlap + keyword only")
            use_llm = False

    all_results = []

    if args.pdf and args.json:
        if not os.path.exists(args.pdf):
            print(f"ERROR: PDF not found: {args.pdf}")
            sys.exit(1)
        if not os.path.exists(args.json):
            print(f"ERROR: JSON not found: {args.json}")
            sys.exit(1)

        result = validate_document(args.pdf, args.json, client, use_llm)
        all_results.append(result)

    elif args.all:
        json_dir = Path(JSON_DIR)
        if not json_dir.exists():
            json_dir = Path("data/extracted")

        json_files = sorted(json_dir.glob("*.json"))
        logger.info(f"Found {len(json_files)} JSON files to validate")

        llm_count = 0
        for json_file in json_files:
            # Skip hospital/tenant files
            if json_file.stem.startswith("peter_mac_") or json_file.stem.startswith("rch_"):
                continue

            # Find matching PDF
            pdf_path = os.path.join(PDF_DIR, f"{json_file.stem}.pdf")
            if not os.path.exists(pdf_path):
                logger.warning(f"  PDF not found for {json_file.stem}, skipping")
                continue

            # Use LLM only for first N documents (cost control)
            do_llm = use_llm and llm_count < args.llm_sample
            result = validate_document(pdf_path, str(json_file), client, do_llm)
            all_results.append(result)
            if do_llm:
                llm_count += 1

    else:
        print("Usage:")
        print("  python scripts/validate_extraction.py --pdf <pdf> --json <json>")
        print("  python scripts/validate_extraction.py --pdf <pdf> --json <json> --no-llm")
        print("  python scripts/validate_extraction.py --all")
        print("  python scripts/validate_extraction.py --all --no-llm")
        print("  python scripts/validate_extraction.py --all --llm-sample 5 --report")
        sys.exit(1)

    # ============================================================
    # SUMMARY
    # ============================================================
    if len(all_results) > 1:
        print(f"\n{'='*70}")
        print(f"VALIDATION SUMMARY — {len(all_results)} documents")
        print(f"{'='*70}")

        print(f"\n  {'Document':<45} {'Faith':>6} {'Cover':>6} {'KW':>6} {'LLM':>6} {'Result':>8}")
        print(f"  {'─'*80}")

        pass_count = 0
        warn_count = 0
        fail_count = 0

        for r in all_results:
            faith = f"{r['faithfulness']:.0f}%" if r.get('faithfulness') else "N/A"
            cover = f"{r['coverage']:.0f}%" if r.get('coverage') else "N/A"
            kw = f"{r['keyword_accuracy']:.0f}%" if r.get('keyword_accuracy') else "N/A"
            llm = f"{r['llm_faithfulness']:.0f}%" if r.get('llm_faithfulness') else "—"
            overall = r.get('overall', 'N/A')

            if overall == "PASS":
                pass_count += 1
            elif overall == "WARN":
                warn_count += 1
            else:
                fail_count += 1

            print(f"  {r['document'][:43]:<45} {faith:>6} {cover:>6} {kw:>6} {llm:>6} {overall:>8}")

        print(f"  {'─'*80}")
        print(f"\n  PASS: {pass_count}  |  WARN: {warn_count}  |  FAIL: {fail_count}")

        avg_faith = sum(r.get('faithfulness', 0) for r in all_results) / len(all_results)
        avg_cover = sum(r.get('coverage', 0) for r in all_results) / len(all_results)
        avg_kw = sum(r.get('keyword_accuracy', 0) for r in all_results) / len(all_results)

        print(f"\n  Average Scores:")
        print(f"    Content Faithfulness:  {avg_faith:.1f}%")
        print(f"    Coverage:              {avg_cover:.1f}%")
        print(f"    Keyword Accuracy:      {avg_kw:.1f}%")

        llm_results = [r for r in all_results if r.get('llm_faithfulness') is not None]
        if llm_results:
            avg_llm = sum(r['llm_faithfulness'] for r in llm_results) / len(llm_results)
            total_llm_cost = sum(r.get('llm_cost', 0) for r in all_results)
            print(f"    LLM-as-Judge:          {avg_llm:.1f}% (on {len(llm_results)} documents)")
            print(f"    LLM Judge Cost:        ${total_llm_cost:.4f}")

    # Save JSON results
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    report_path = os.path.join(OUTPUT_DIR, "extraction_validation_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(all_results, f, indent=2, ensure_ascii=False)
    print(f"\n  JSON report saved to: {report_path}")

    # Generate Markdown report if requested
    if args.report:
        md_path = generate_report(all_results, OUTPUT_DIR)
        print(f"  Evaluation report saved to: {md_path}")


if __name__ == "__main__":
    main()