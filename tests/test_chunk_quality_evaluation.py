#!/usr/bin/env python3
"""
Chunk Quality Evaluation Test

Evaluates all chunks in the database and produces a comprehensive quality report.

REQUIREMENTS:
- sentence-transformers (for coherence scoring)
- spacy with en_core_web_sm model (for NER)

Run inside Docker container (recommended):
    docker compose exec api pytest tests/test_chunk_quality_evaluation.py -v -s

Or run directly (limited functionality):
    python tests/test_chunk_quality_evaluation.py

METRICS EVALUATED:
1. Completeness (0-100): Syntactic completeness
2. Coherence (0-100): Semantic flow [requires sentence-transformers]
3. Information Density (0-100): Domain content richness [requires spacy]
4. Self-Sufficiency (0-100): Context independence
5. Length Appropriateness (0-100): Optimal chunk sizing
"""

import os
import sys
import json
import logging
import pytest
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# Import the metrics framework
from tests.test_chunk_quality_metrics import (
    DatabaseChunkEvaluator,
    print_evaluation_summary
)

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@pytest.mark.usefixtures("_allow_http_for_model_loading")
def test_evaluate_all_chunks():
    """
    Pytest-compatible test that evaluates all chunks.

    This test:
    1. Connects to the database
    2. Fetches all chunks
    3. Evaluates quality across 5 metrics
    4. Prints comprehensive report
    5. Exports results to JSON (optional)

    Note: This test requires HTTP access to load the sentence-transformers model.
    """
    logger.info("Starting chunk quality evaluation...")

    # ============================================================================
    # TABLE SELECTION: Choose which chunking strategy to evaluate
    # ============================================================================
    # Options:
    #   - "chunks"          : Original character-based chunking (700-900 chars)
    #   - "chunks_semantic" : LlamaIndex semantic chunking (512 tokens ≈ 2000 chars)
    # ============================================================================
    TABLE_NAME = "chunks_semantic"  # <-- CHANGE THIS to switch between chunk tables
    # ============================================================================

    try:
        # Create evaluator
        evaluator = DatabaseChunkEvaluator()

        # Evaluate all chunks (no limit)
        logger.info(f"Evaluating all chunks from {TABLE_NAME} table...")
        results = evaluator.evaluate_all_chunks(limit=None, table=TABLE_NAME)

        # Print summary to console
        print_evaluation_summary(results)

        # Export to JSON for further analysis
        output_file = "chunk_quality_report.json"
        with open(output_file, 'w') as f:
            json.dump(results, f, indent=2)

        logger.info(f"Results exported to: {output_file}")

        # Basic assertions
        assert results['total_chunks'] > 0, "No chunks found in database"
        assert 'statistics' in results, "Missing statistics in results"

        # Report quality thresholds
        overall_mean = results['statistics']['overall_quality']['mean']

        if overall_mean >= 70:
            logger.info(f"EXCELLENT: Overall quality score is {overall_mean:.2f}/100")
        elif overall_mean >= 50:
            logger.info(f"FAIR: Overall quality score is {overall_mean:.2f}/100 - consider optimizing chunking")
        else:
            logger.warning(f"POOR: Overall quality score is {overall_mean:.2f}/100 - chunking strategy needs improvement")

        # The test always passes - this is for analysis, not validation
        return results

    except Exception as e:
        logger.error(f"Evaluation failed: {e}", exc_info=True)
        raise


def main():
    """Run evaluation standalone (outside pytest)."""
    try:
        results = test_evaluate_all_chunks()

        print("\n" + "=" * 80)
        print("EVALUATION COMPLETE")
        print("=" * 80)
        print(f"\nResults saved to: chunk_quality_report.json")
        print("\nTo analyze results in Python:")
        print("  import json")
        print("  with open('chunk_quality_report.json') as f:")
        print("      data = json.load(f)")
        print("  print(data['statistics'])")
        print()

        return 0

    except Exception as e:
        logger.error(f"Error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
