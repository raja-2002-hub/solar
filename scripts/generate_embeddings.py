"""
Embedding Generator for Solara Phase 2
========================================

Generates 384-dim embeddings using all-MiniLM-L6-v2 for chunked documents.
Embeds the `embed_text` field (optimised for search), not the full `text`.

Usage:
    cd solara-ds-dev

    # Embed medium chunks (default)
    python scripts/generate_embeddings.py --variant medium

    # Embed all 3 variants for benchmarking
    python scripts/generate_embeddings.py --all

    # Embed a specific chunks file
    python scripts/generate_embeddings.py --input data/chunked/medium/all_chunks_medium.json
"""

import os
import sys
import json
import time
import argparse
import logging
import numpy as np
from pathlib import Path
from typing import List, Dict, Any

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# ============================================================
# CONFIGURATION
# ============================================================
CHUNKED_DIR = "data/chunked"
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIM = 384
BATCH_SIZE = 64  # Sentences per batch for embedding

VARIANTS = ["small", "medium", "large"]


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

        logger.info(f"Loading embedding model: {MODEL_NAME}")
        _model = SentenceTransformer(MODEL_NAME)
        logger.info(f"Model loaded. Max seq length: {_model.max_seq_length}, dim: {EMBEDDING_DIM}")
    return _model


def embed_texts(texts: List[str], batch_size: int = BATCH_SIZE) -> np.ndarray:
    """Generate normalised embeddings for a list of texts."""
    model = get_model()

    logger.info(f"Embedding {len(texts)} texts in batches of {batch_size}")
    t0 = time.time()

    embeddings = model.encode(
        texts,
        batch_size=batch_size,
        normalize_embeddings=True,
        show_progress_bar=True,
        convert_to_numpy=True,
    )

    elapsed = time.time() - t0
    rate = len(texts) / elapsed if elapsed > 0 else 0
    logger.info(f"Embedded {len(texts)} texts in {elapsed:.1f}s ({rate:.0f} texts/sec)")

    return embeddings


# ============================================================
# PROCESS CHUNKS
# ============================================================
def generate_embeddings_for_file(input_path: str, output_path: str = None) -> Dict[str, Any]:
    """
    Load chunks JSON, generate embeddings from embed_text, save result.

    Output format: same JSON but each chunk gets an 'embedding' field (list of 384 floats).
    Also saves a separate .npy file with just the embedding matrix for fast loading.
    """
    # Load chunks
    with open(input_path, "r", encoding="utf-8") as f:
        chunks = json.load(f)

    if not chunks:
        logger.warning(f"No chunks found in {input_path}")
        return {"input": input_path, "chunks": 0, "time_s": 0}

    logger.info(f"Loaded {len(chunks)} chunks from {input_path}")

    # Extract embed_text fields
    embed_texts_list = []
    for chunk in chunks:
        embed_text = chunk.get("embed_text", "")
        if not embed_text:
            # Fallback to text if embed_text missing
            embed_text = chunk.get("text", "")[:600]
        embed_texts_list.append(embed_text)

    # Generate embeddings
    embeddings = embed_texts(embed_texts_list)

    # Validate
    assert embeddings.shape == (len(chunks), EMBEDDING_DIM), \
        f"Shape mismatch: {embeddings.shape} vs expected ({len(chunks)}, {EMBEDDING_DIM})"

    # Check for zero vectors
    zero_count = np.sum(np.all(embeddings == 0, axis=1))
    if zero_count > 0:
        logger.warning(f"Found {zero_count} zero vectors!")

    # Attach embeddings to chunks
    for i, chunk in enumerate(chunks):
        chunk["embedding"] = embeddings[i].tolist()

    # Determine output path
    if output_path is None:
        input_p = Path(input_path)
        output_path = str(input_p.parent / f"{input_p.stem}_with_embeddings.json")

    # Save JSON with embeddings
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(chunks, f, ensure_ascii=False)
    logger.info(f"Saved chunks + embeddings to {output_path}")

    # Also save numpy matrix for fast loading
    npy_path = output_path.replace(".json", ".npy")
    np.save(npy_path, embeddings)
    logger.info(f"Saved embedding matrix to {npy_path} ({embeddings.shape})")

    # Save chunk IDs alongside for alignment
    ids_path = output_path.replace(".json", "_ids.json")
    chunk_ids = [c.get("chunk_id", f"chunk_{i}") for i, c in enumerate(chunks)]
    with open(ids_path, "w", encoding="utf-8") as f:
        json.dump(chunk_ids, f)

    # Stats
    norms = np.linalg.norm(embeddings, axis=1)
    stats = {
        "input": input_path,
        "output": output_path,
        "chunks": len(chunks),
        "embedding_dim": EMBEDDING_DIM,
        "zero_vectors": int(zero_count),
        "norm_mean": float(np.mean(norms)),
        "norm_std": float(np.std(norms)),
        "norm_min": float(np.min(norms)),
        "norm_max": float(np.max(norms)),
        "file_size_mb": os.path.getsize(output_path) / (1024 * 1024),
    }

    return stats


# ============================================================
# MAIN
# ============================================================
def main():
    parser = argparse.ArgumentParser(description="Generate embeddings for chunked documents")
    parser.add_argument("--variant", type=str, choices=VARIANTS,
                        help="Chunk variant to embed (small/medium/large)")
    parser.add_argument("--all", action="store_true",
                        help="Embed all 3 variants")
    parser.add_argument("--input", type=str,
                        help="Embed a specific chunks JSON file")
    parser.add_argument("--batch-size", type=int, default=BATCH_SIZE,
                        help=f"Batch size for embedding (default: {BATCH_SIZE})")
    args = parser.parse_args()

    batch_size = args.batch_size

    if args.input:
        # Single file
        if not os.path.exists(args.input):
            print(f"ERROR: File not found: {args.input}")
            sys.exit(1)
        stats = generate_embeddings_for_file(args.input)
        _print_stats([stats])

    elif args.all:
        # All variants
        all_stats = []
        for variant in VARIANTS:
            input_path = os.path.join(CHUNKED_DIR, variant, f"all_chunks_{variant}.json")
            if not os.path.exists(input_path):
                logger.warning(f"Variant '{variant}' not found at {input_path}, skipping")
                continue

            print(f"\n{'='*60}")
            print(f"EMBEDDING VARIANT: {variant.upper()}")
            print(f"{'='*60}")

            stats = generate_embeddings_for_file(input_path)
            all_stats.append({"variant": variant, **stats})

        _print_stats(all_stats)

    elif args.variant:
        # Single variant
        input_path = os.path.join(CHUNKED_DIR, args.variant, f"all_chunks_{args.variant}.json")
        if not os.path.exists(input_path):
            print(f"ERROR: Variant '{args.variant}' not found at {input_path}")
            print(f"Run: python scripts/chunk_documents.py --benchmark")
            sys.exit(1)

        stats = generate_embeddings_for_file(input_path)
        _print_stats([stats])

    else:
        print("Usage:")
        print("  python scripts/generate_embeddings.py --variant medium")
        print("  python scripts/generate_embeddings.py --all")
        print("  python scripts/generate_embeddings.py --input data/chunked/medium/all_chunks_medium.json")
        sys.exit(1)


def _print_stats(all_stats: List[Dict[str, Any]]):
    """Print embedding summary."""
    print(f"\n{'='*60}")
    print(f"EMBEDDING SUMMARY")
    print(f"{'='*60}")

    for s in all_stats:
        variant = s.get("variant", "custom")
        print(f"\n  Variant: {variant}")
        print(f"    Chunks embedded: {s.get('chunks', 0):,}")
        print(f"    Embedding dim:   {s.get('embedding_dim', 0)}")
        print(f"    Zero vectors:    {s.get('zero_vectors', 0)}")
        print(f"    Norm (mean):     {s.get('norm_mean', 0):.4f}")
        print(f"    Norm (std):      {s.get('norm_std', 0):.6f}")
        print(f"    File size:       {s.get('file_size_mb', 0):.1f} MB")
        print(f"    Output:          {s.get('output', 'N/A')}")

    if len(all_stats) > 1:
        print(f"\n  {'Variant':<10} {'Chunks':>8} {'File Size':>10} {'Zero Vecs':>10}")
        print(f"  {'-'*40}")
        for s in all_stats:
            print(f"  {s.get('variant', '?'):<10} {s.get('chunks', 0):>8} {s.get('file_size_mb', 0):>9.1f}MB {s.get('zero_vectors', 0):>10}")

    print(f"\n  Next: python scripts/eval_chunk_retrieval.py --all")


if __name__ == "__main__":
    main()