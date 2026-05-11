#!/usr/bin/env python3
"""
Chunk Quality Evaluation - Sample Test (Fast)

Evaluates a SAMPLE of chunks (100-500) for quick feedback.
Use this for rapid iteration when testing chunking strategies.

Run in Docker container:
    docker compose exec api python tests/test_chunk_quality_sample.py

For full evaluation (all 4328 chunks - takes ~30 mins):
    docker compose exec api python tests/test_chunk_quality_evaluation.py
"""

import sys
import json
import logging
from pathlib import Path

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from tests.test_chunk_quality_metrics import (
    DatabaseChunkEvaluator,
    print_evaluation_summary
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def main():
    """Run evaluation on sample of chunks."""

    # ============================================================================
    # CONFIGURATION: Adjust these settings as needed
    # ============================================================================

    # Configurable sample size
    SAMPLE_SIZE = 200  # Adjust this (100-500 recommended for quick testing)

    # ============================================================================
    # TABLE SELECTION: Choose which chunking strategy to evaluate
    # ============================================================================
    # Options:
    #   - "chunks"          : Original character-based chunking (700-900 chars)
    #   - "chunks_semantic" : LlamaIndex semantic chunking (512 tokens ≈ 2000 chars)
    # ============================================================================
    TABLE_NAME = "chunks_semantic"  # <-- CHANGE THIS to switch between chunk tables
    # ============================================================================

    logger.info(f"Starting SAMPLE chunk quality evaluation (n={SAMPLE_SIZE})...")
    logger.info(f"Evaluating from table: {TABLE_NAME}")

    try:
        evaluator = DatabaseChunkEvaluator()

        # Evaluate sample
        logger.info(f"Evaluating {SAMPLE_SIZE} chunks from {TABLE_NAME} table...")
        results = evaluator.evaluate_all_chunks(limit=SAMPLE_SIZE, table=TABLE_NAME)

        # Print summary
        print_evaluation_summary(results)

        # Export results
        table_suffix = TABLE_NAME.replace("chunks", "").replace("_", "") or "original"
        output_file = f"chunk_quality_sample_{table_suffix}_{SAMPLE_SIZE}.json"
        with open(output_file, 'w') as f:
            json.dump(results, f, indent=2)

        logger.info(f"Results exported to: {output_file}")

        # Report
        overall_mean = results['statistics']['overall_quality']['mean']
        coherence_mean = results['statistics']['coherence']['mean']

        print("\n" + "=" * 80)
        print(f"SAMPLE EVALUATION COMPLETE (n={SAMPLE_SIZE})")
        print(f"Table: {TABLE_NAME}")
        print("=" * 80)
        print(f"Overall Quality Score: {overall_mean:.2f}/100")
        print(f"Coherence Score: {coherence_mean:.2f}/100")
        print()

        if coherence_mean > 0:
            print("[OK] Coherence scoring is working!")
        else:
            print("[!] Coherence score is 0 - check if sentence-transformers is loaded")
        print()

        return 0

    except Exception as e:
        logger.error(f"Error: {e}", exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
