"""
Retrieval Evaluation for Chunk Size Comparison
================================================

Tests chunk variants (small/medium/large) against eval queries
using cosine similarity search. Measures Hit Rate and MRR.

No database needed — loads embeddings from .npy files and
does in-memory vector search.

Usage:
    cd solara-ds-dev

    # Evaluate all 3 variants
    python scripts/eval_chunk_retrieval.py --all

    # Evaluate single variant
    python scripts/eval_chunk_retrieval.py --variant medium

    # Custom top-k
    python scripts/eval_chunk_retrieval.py --all --top-k 5
"""

import os
import sys
import json
import csv
import time
import argparse
import logging
import numpy as np
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ============================================================
# CONFIGURATION
# ============================================================
CHUNKED_DIR = "data/chunked"
EVAL_DATASET = "data/eval/ragas_evaluation_dataset_with_hospital_id.csv"
OUTPUT_DIR = "data/eval"
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIM = 384

VARIANTS = ["small", "medium", "large"]
DEFAULT_TOP_K = 5

# Document title mappings (eval dataset expected_doc_title -> our doc names)
# The eval dataset uses short names; our files use full names
DOC_TITLE_MAP = {
    "about-ovarian-cancer": "cancer-council-booklet-ovarian-cancer",
    "about-breast-cancer": "cancer-council-booklet-breast-cancer",
    "about-lung-cancer": "cancer-council-booklet-lung-cancer",
    "about-prostate-cancer": "cancer-council-booklet-prostate-cancer",
    "about-bowel-cancer": "cancer-council-booklet-colorectal-cancer",
    "about-skin-cancer": "cancer-council-booklet-skin-cancer",
    "about-bladder-cancer": "cancer-council-booklet-bladder-cancer",
    "about-brain-cancer": "cancer-council-booklet-brain-cancer",
    "about-cervical-cancer": "cancer-council-booklet-cervical-cancer",
    "about-head-and-neck-cancer": "cancer-council-booklet-head-and-neck-cancer",
    "about-kidney-cancer": "cancer-council-booklet-kidney-cancer",
    "about-liver-cancer": "cancer-council-booklet-liver-cancer",
    "about-myeloma": "cancer-council-booklet-myeloma",
    "about-pancreatic-cancer": "cancer-council-booklet-pancreatic-cancer",
    "about-stomach-oesophageal-cancer": "cancer-council-booklet-stomach-oesophageal-cancer",
    "about-thyroid-cancer": "cancer-council-booklet-thyroid-cancer",
    "about-uterine-cancer": "cancer-council-booklet-uterine-cancer",
    "understanding-chemotherapy": "cancer-council-booklet-understanding-chemotherapy",
    "understanding-radiation-therapy": "cancer-council-booklet-understanding-radiation-therapy",
    "understanding-surgery": "cancer-council-booklet-surgery",
    "understanding-immunotherapy": "understanding-immunotherapy",
    "understanding-clinical-trials": "understanding-clinical-trials-and-research",
    "understanding-complementary-therapies": "cancer-council-booklet-complementary-therapies",
    "understanding-palliative-care": "cancer-council-booklet-palliative-care",
    "understanding-nutrition": "cancer-council-booklet-understanding-nutrition-and-cancer",
    "cancer-pain": "cancer-council-booklet-cancer-pain",
    "emotions-and-cancer": "understanding-emotions-and-cancer-cancer-council-booklet",
    "sexuality-and-cancer": "understanding-sexuality-intimacy-and-cancer-cancer-council-booklet",
    "fertility-and-cancer": "understanding-fertility-and-cancer",
    "talking-to-kids": "talking-to-kids-about-cancer-cancer-council-booklet",
    "cancer-support-groups": "understanding-cancer-support-groups",
    "cancer-and-finances": "cancer-and-your-finances-cancer-council-booklet",
    "cancer-care-rights": "cancer-care-and-your-rights-cancer-council-booklet",
    "peter-mac-inpatient": "peter_mac_inpatient-guide",
    "peter-mac-referrals": "peter_mac_referrals",
    "peter-mac-getting-here": "peter_mac_getting-here-melbourne",
    "peter-mac-private-public": "peter_mac_private-vs-public-faq",
    "rch-before-you-come": "rch_before-you-come",
    "rch-guide": "rch_guide-to-rch",
}


# ============================================================
# EMBEDDING MODEL
# ============================================================
_model = None

def get_model():
    """Load sentence-transformers model (lazy singleton)."""
    global _model
    if _model is None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError:
            print("ERROR: pip install sentence-transformers")
            sys.exit(1)
        logger.info(f"Loading model: {MODEL_NAME}")
        _model = SentenceTransformer(MODEL_NAME)
    return _model


def embed_query(query: str) -> np.ndarray:
    """Embed a single query."""
    model = get_model()
    return model.encode(query, normalize_embeddings=True, convert_to_numpy=True)


# ============================================================
# LOAD DATA
# ============================================================
def load_eval_queries(eval_path: str) -> List[Dict[str, Any]]:
    """Load evaluation queries from CSV."""
    queries = []
    with open(eval_path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            expected_doc = row.get("expected_doc_title", "").strip()
            # Map short name to full doc name
            mapped_doc = DOC_TITLE_MAP.get(expected_doc, expected_doc)

            queries.append({
                "id": row.get("question_id", ""),
                "question": row.get("question", ""),
                "expected_doc": mapped_doc,
                "expected_doc_raw": expected_doc,
                "source_type": row.get("expected_source_type", ""),
                "difficulty": row.get("difficulty", ""),
                "hospital_id": row.get("hospital_id", ""),
            })
    return queries


def load_variant_data(variant: str) -> Tuple[List[Dict], np.ndarray]:
    """Load chunks and embeddings for a variant."""
    chunks_path = os.path.join(CHUNKED_DIR, variant, f"all_chunks_{variant}_with_embeddings.json")
    npy_path = os.path.join(CHUNKED_DIR, variant, f"all_chunks_{variant}_with_embeddings.npy")

    if not os.path.exists(chunks_path):
        raise FileNotFoundError(f"Embeddings not found: {chunks_path}\nRun: python scripts/generate_embeddings.py --variant {variant}")

    # Load chunks metadata
    with open(chunks_path, "r", encoding="utf-8") as f:
        chunks = json.load(f)

    # Load embeddings (prefer .npy for speed)
    if os.path.exists(npy_path):
        embeddings = np.load(npy_path)
        logger.info(f"Loaded {variant}: {len(chunks)} chunks, embeddings from .npy ({embeddings.shape})")
    else:
        # Fall back to extracting from JSON
        embeddings = np.array([c["embedding"] for c in chunks], dtype=np.float32)
        logger.info(f"Loaded {variant}: {len(chunks)} chunks, embeddings from JSON ({embeddings.shape})")

    assert len(chunks) == embeddings.shape[0], f"Mismatch: {len(chunks)} chunks vs {embeddings.shape[0]} embeddings"
    return chunks, embeddings


# ============================================================
# RETRIEVAL
# ============================================================
def retrieve_topk(
    query_embedding: np.ndarray,
    embeddings: np.ndarray,
    chunks: List[Dict],
    k: int = 5,
    hospital_id: str = None,
) -> List[Tuple[Dict, float]]:
    """
    Cosine similarity search (in-memory).

    Returns list of (chunk, similarity_score) tuples.
    """
    # Cosine similarity (embeddings are already normalised, so dot product = cosine sim)
    similarities = np.dot(embeddings, query_embedding)

    # Apply tenant filtering if needed
    if hospital_id:
        for i, chunk in enumerate(chunks):
            chunk_hospital = chunk.get("hospital_id")
            chunk_source = chunk.get("source_type", "national")
            # Hospital user sees: their hospital docs + all national docs
            if chunk_source == "hospital" and chunk_hospital != hospital_id:
                similarities[i] = -1.0  # Exclude other hospitals

    # Get top-k indices
    top_indices = np.argsort(similarities)[::-1][:k]

    results = []
    for idx in top_indices:
        results.append((chunks[idx], float(similarities[idx])))

    return results


# ============================================================
# EVALUATION METRICS
# ============================================================
def evaluate_variant(
    variant: str,
    chunks: List[Dict],
    embeddings: np.ndarray,
    queries: List[Dict[str, Any]],
    top_k: int = 5,
) -> Dict[str, Any]:
    """
    Evaluate retrieval quality for a chunk variant.

    Metrics:
    - Hit Rate @k: fraction of queries where the expected doc appears in top-k
    - MRR @k: Mean Reciprocal Rank (1/rank of first relevant result)
    - Avg Similarity: average cosine similarity of top-1 result
    """
    hits = 0
    reciprocal_ranks = []
    similarities = []
    per_query_results = []
    misses = []

    # Get set of all doc_ids in this variant
    available_docs = set(c.get("doc_id", "") for c in chunks)

    for query in queries:
        q_text = query["question"]
        expected_doc = query["expected_doc"]
        hospital_id = query.get("hospital_id", "").strip() or None

        # Check if expected doc exists in our chunks
        if expected_doc not in available_docs:
            # Try partial match
            matched = False
            for doc_id in available_docs:
                if expected_doc in doc_id or doc_id in expected_doc:
                    expected_doc = doc_id
                    matched = True
                    break
            if not matched:
                logger.debug(f"  Query {query['id']}: expected doc '{expected_doc}' not in chunks, skipping")
                continue

        # Embed query
        q_embedding = embed_query(q_text)

        # Retrieve
        results = retrieve_topk(q_embedding, embeddings, chunks, k=top_k, hospital_id=hospital_id)

        # Check if expected doc appears in results
        hit = False
        rank = None
        for i, (chunk, sim) in enumerate(results):
            if chunk.get("doc_id", "") == expected_doc:
                if not hit:
                    hit = True
                    rank = i + 1
                break

        if hit:
            hits += 1
            reciprocal_ranks.append(1.0 / rank)
        else:
            reciprocal_ranks.append(0.0)
            misses.append({
                "query_id": query["id"],
                "question": q_text[:80],
                "expected_doc": expected_doc,
                "top_docs": [r[0].get("doc_id", "?") for r in results[:3]],
                "top_sims": [f"{r[1]:.3f}" for r in results[:3]],
            })

        # Top-1 similarity
        if results:
            similarities.append(results[0][1])

        per_query_results.append({
            "query_id": query["id"],
            "hit": hit,
            "rank": rank,
            "top1_doc": results[0][0].get("doc_id", "?") if results else "none",
            "top1_sim": results[0][1] if results else 0,
            "top1_heading": results[0][0].get("heading", "?") if results else "none",
        })

    total = len(reciprocal_ranks)
    hit_rate = (hits / total * 100) if total else 0
    mrr = (sum(reciprocal_ranks) / total) if total else 0
    avg_sim = (sum(similarities) / len(similarities)) if similarities else 0

    return {
        "variant": variant,
        "total_chunks": len(chunks),
        "total_queries": total,
        "top_k": top_k,
        "hit_rate": hit_rate,
        "hits": hits,
        "mrr": mrr,
        "avg_top1_similarity": avg_sim,
        "misses": misses,
        "per_query": per_query_results,
    }


# ============================================================
# MAIN
# ============================================================
def main():
    parser = argparse.ArgumentParser(description="Evaluate retrieval quality across chunk variants")
    parser.add_argument("--variant", type=str, choices=VARIANTS, help="Evaluate single variant")
    parser.add_argument("--all", action="store_true", help="Evaluate all 3 variants")
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K, help=f"Top-k for retrieval (default: {DEFAULT_TOP_K})")
    parser.add_argument("--eval-dataset", type=str, default=EVAL_DATASET, help="Eval dataset CSV")
    args = parser.parse_args()

    # Load eval queries
    if not os.path.exists(args.eval_dataset):
        print(f"ERROR: Eval dataset not found: {args.eval_dataset}")
        sys.exit(1)

    queries = load_eval_queries(args.eval_dataset)
    logger.info(f"Loaded {len(queries)} eval queries")

    variants_to_eval = VARIANTS if args.all else [args.variant] if args.variant else []

    if not variants_to_eval:
        print("Usage:")
        print("  python scripts/eval_chunk_retrieval.py --all")
        print("  python scripts/eval_chunk_retrieval.py --variant medium")
        sys.exit(1)

    all_results = []

    for variant in variants_to_eval:
        print(f"\n{'='*60}")
        print(f"EVALUATING: {variant.upper()} chunks")
        print(f"{'='*60}")

        try:
            chunks, embeddings = load_variant_data(variant)
        except FileNotFoundError as e:
            print(f"  SKIPPED: {e}")
            continue

        result = evaluate_variant(variant, chunks, embeddings, queries, top_k=args.top_k)
        all_results.append(result)

        # Print per-variant results
        print(f"\n  Chunks:      {result['total_chunks']:,}")
        print(f"  Queries:     {result['total_queries']}")
        print(f"  Top-k:       {result['top_k']}")
        print(f"  Hit Rate:    {result['hit_rate']:.1f}% ({result['hits']}/{result['total_queries']})")
        print(f"  MRR:         {result['mrr']:.3f}")
        print(f"  Avg Top-1 Similarity: {result['avg_top1_similarity']:.3f}")

        if result["misses"]:
            print(f"\n  Misses ({len(result['misses'])}):")
            for m in result["misses"][:10]:
                print(f"    [{m['query_id']}] \"{m['question']}...\"")
                print(f"      Expected: {m['expected_doc']}")
                print(f"      Got: {m['top_docs']}")

    # ============================================================
    # COMPARISON TABLE
    # ============================================================
    if len(all_results) > 1:
        print(f"\n\n{'='*70}")
        print(f"CHUNK SIZE COMPARISON — Retrieval Quality")
        print(f"{'='*70}")

        print(f"\n  {'Variant':<10} {'Chunks':>8} {'Hit Rate':>10} {'MRR':>8} {'Avg Sim':>9} {'Misses':>8}")
        print(f"  {'-'*56}")

        best_hr = max(r["hit_rate"] for r in all_results)
        best_mrr = max(r["mrr"] for r in all_results)

        for r in all_results:
            hr_mark = " *" if r["hit_rate"] == best_hr else ""
            mrr_mark = " *" if r["mrr"] == best_mrr else ""
            misses = r["total_queries"] - r["hits"]
            print(f"  {r['variant']:<10} {r['total_chunks']:>8} {r['hit_rate']:>8.1f}%{hr_mark} {r['mrr']:>7.3f}{mrr_mark} {r['avg_top1_similarity']:>9.3f} {misses:>8}")

        # Recommendation
        print(f"\n  * = best score")
        best = max(all_results, key=lambda r: r["hit_rate"] * 0.6 + r["mrr"] * 0.4)
        print(f"\n  RECOMMENDED: {best['variant'].upper()}")
        print(f"    Hit Rate: {best['hit_rate']:.1f}% | MRR: {best['mrr']:.3f} | Chunks: {best['total_chunks']:,}")

        # Retrieval chunks needed analysis
        print(f"\n  Chunks-to-context tradeoff:")
        for r in all_results:
            chunks_per_query = r["top_k"]
            avg_chars = {"small": 343, "medium": 686, "large": 995}.get(r["variant"], 500)
            context_chars = chunks_per_query * avg_chars
            context_tokens = context_chars / 3.2
            print(f"    {r['variant']:<10}: {chunks_per_query} chunks x ~{avg_chars} chars = ~{context_chars:,.0f} chars (~{context_tokens:,.0f} tokens) context")

    # Save results
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    report_path = os.path.join(OUTPUT_DIR, "chunk_retrieval_eval.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(all_results, f, indent=2, ensure_ascii=False)
    print(f"\n  Results saved to: {report_path}")


if __name__ == "__main__":
    main()
