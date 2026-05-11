"""
Evaluate Semantic vs Character-based Chunking

This script tests various queries against both chunking strategies and compares:
- Retrieval quality (bi-encoder distances)
- Reranking quality (cross-encoder scores)
- Response quality
- Chunk relevance

Usage:
    python scripts/evaluate_chunking.py
"""

import os
import sys
import json
import requests
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Any

# Fix Windows console encoding
if sys.platform == "win32":
    import codecs
    sys.stdout = codecs.getwriter("utf-8")(sys.stdout.detach())

# Test queries covering different topics and complexity levels
TEST_QUERIES = [
    # Simple definitional queries
    {
        "query": "What is chemotherapy?",
        "category": "definitional",
        "expected_topic": "chemotherapy"
    },
    {
        "query": "What is radiation therapy?",
        "category": "definitional",
        "expected_topic": "radiation_therapy"
    },
    {
        "query": "What is immunotherapy?",
        "category": "definitional",
        "expected_topic": "immunotherapy"
    },

    # Treatment comparison queries
    {
        "query": "What are the side effects of chemotherapy?",
        "category": "side_effects",
        "expected_topic": "chemotherapy_side_effects"
    },
    {
        "query": "How does radiation therapy work?",
        "category": "mechanism",
        "expected_topic": "radiation_therapy_mechanism"
    },

    # Specific treatment queries
    {
        "query": "What is brachytherapy?",
        "category": "specific_treatment",
        "expected_topic": "brachytherapy"
    },
    {
        "query": "What is palliative care?",
        "category": "care_type",
        "expected_topic": "palliative_care"
    },

    # Cancer type queries
    {
        "query": "What are the symptoms of lung cancer?",
        "category": "symptoms",
        "expected_topic": "lung_cancer_symptoms"
    },
    {
        "query": "How is breast cancer treated?",
        "category": "treatment_approach",
        "expected_topic": "breast_cancer_treatment"
    },

    # Complex multi-part queries
    {
        "query": "What is the difference between chemotherapy and radiation therapy?",
        "category": "comparison",
        "expected_topic": "treatment_comparison"
    },
]

API_URL = "http://localhost:8000/ai/answer"
LOG_DIR = Path("data/log_files")
RETRIEVAL_LOG = LOG_DIR / "retrieval_debug_latest-query.log"


def run_query(query: str, session_id: str) -> Dict[str, Any]:
    """Run a query against the API and return the response"""
    payload = {
        "query": query,
        "session_id": session_id,
        "user_id": "eval-user",
        "scope": "national"
    }

    try:
        response = requests.post(API_URL, json=payload, timeout=30)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        return {"error": str(e)}


def parse_retrieval_log() -> Dict[str, Any]:
    """Parse the retrieval debug log to extract metrics"""
    if not RETRIEVAL_LOG.exists():
        return {}

    with open(RETRIEVAL_LOG, "r", encoding="utf-8") as f:
        content = f.read()

    # Extract key metrics
    metrics = {
        "timestamp": None,
        "original_query": None,
        "rewritten_query": None,
        "bi_encoder_chunks": [],
        "cross_encoder_chunks": [],
    }

    lines = content.split("\n")
    for i, line in enumerate(lines):
        if line.startswith("Timestamp:"):
            metrics["timestamp"] = line.split(":", 1)[1].strip()
        elif line.startswith("Original Query:"):
            metrics["original_query"] = line.split(":", 1)[1].strip()
        elif line.startswith("Rewritten/Expanded Query:"):
            metrics["rewritten_query"] = line.split(":", 1)[1].strip()
        elif line.startswith("Retrieved") and "chunks (bi-encoder)" in line:
            # Parse number of chunks
            count = int(line.split()[1])
            metrics["bi_encoder_count"] = count
        elif "bi-encoder distance:" in line:
            # Extract distance
            distance = float(line.split(":")[-1].strip())
            metrics["bi_encoder_chunks"].append(distance)
        elif "cross-encoder score:" in line:
            # Extract score
            score = float(line.split(":")[-1].strip())
            metrics["cross_encoder_chunks"].append(score)

    return metrics


def evaluate_chunking_strategy(strategy: str, output_file: Path):
    """Evaluate all test queries with a specific chunking strategy"""
    print(f"\n{'='*80}")
    print(f"Evaluating: {strategy.upper()} Chunking")
    print(f"{'='*80}\n")

    results = {
        "strategy": strategy,
        "timestamp": datetime.now().isoformat(),
        "queries": []
    }

    for i, test_case in enumerate(TEST_QUERIES, 1):
        query = test_case["query"]
        print(f"[{i}/{len(TEST_QUERIES)}] Testing: {query}")

        session_id = f"eval-{strategy}-{i}"

        # Run query
        response = run_query(query, session_id)

        # Parse retrieval metrics
        retrieval_metrics = parse_retrieval_log()

        # Collect results
        query_result = {
            **test_case,
            "response": response.get("answer", ""),
            "latency_ms": response.get("latency_ms", 0),
            "k_used": response.get("k_used", 0),
            "citations_count": len(response.get("citations", [])),
            "retrieval_metrics": retrieval_metrics,
            "error": response.get("error"),
        }

        results["queries"].append(query_result)

        # Print summary
        if retrieval_metrics.get("bi_encoder_chunks"):
            avg_distance = sum(retrieval_metrics["bi_encoder_chunks"][:5]) / min(5, len(retrieval_metrics["bi_encoder_chunks"]))
            print(f"  [OK] Avg bi-encoder distance (top 5): {avg_distance:.4f}")

        if retrieval_metrics.get("cross_encoder_chunks"):
            avg_score = sum(retrieval_metrics["cross_encoder_chunks"]) / len(retrieval_metrics["cross_encoder_chunks"])
            print(f"  [OK] Avg cross-encoder score: {avg_score:.4f}")

        print(f"  [OK] Response length: {len(query_result['response'])} chars\n")

    # Save results
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    print(f"[SAVED] Results saved to: {output_file}\n")
    return results


def generate_comparison_report(semantic_results: Dict, character_results: Dict, output_file: Path):
    """Generate a comparison report between semantic and character chunking"""
    report = []
    report.append("="*80)
    report.append("SEMANTIC vs CHARACTER CHUNKING EVALUATION REPORT")
    report.append("="*80)
    report.append(f"\nGenerated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")

    # Overall statistics
    report.append("## OVERALL STATISTICS\n")

    for strategy_name, results in [("Semantic", semantic_results), ("Character", character_results)]:
        report.append(f"### {strategy_name} Chunking:")

        queries = results["queries"]

        # Average metrics
        avg_latency = sum(q["latency_ms"] for q in queries) / len(queries)
        avg_citations = sum(q["citations_count"] for q in queries) / len(queries)

        # Retrieval quality
        all_bi_distances = []
        all_ce_scores = []
        for q in queries:
            metrics = q.get("retrieval_metrics", {})
            all_bi_distances.extend(metrics.get("bi_encoder_chunks", [])[:5])  # Top 5
            all_ce_scores.extend(metrics.get("cross_encoder_chunks", []))

        avg_bi_distance = sum(all_bi_distances) / len(all_bi_distances) if all_bi_distances else 0
        avg_ce_score = sum(all_ce_scores) / len(all_ce_scores) if all_ce_scores else 0

        report.append(f"  - Avg Latency: {avg_latency:.0f}ms")
        report.append(f"  - Avg Citations: {avg_citations:.1f}")
        report.append(f"  - Avg Bi-Encoder Distance (top 5): {avg_bi_distance:.4f} (lower is better)")
        report.append(f"  - Avg Cross-Encoder Score: {avg_ce_score:.4f} (higher is better)")
        report.append("")

    # Query-by-query comparison
    report.append("\n## QUERY-BY-QUERY COMPARISON\n")

    for i, (sem_q, char_q) in enumerate(zip(semantic_results["queries"], character_results["queries"]), 1):
        report.append(f"### {i}. {sem_q['query']}")
        report.append(f"   Category: {sem_q['category']}\n")

        # Semantic metrics
        sem_metrics = sem_q.get("retrieval_metrics", {})
        sem_bi_avg = sum(sem_metrics.get("bi_encoder_chunks", [])[:5]) / min(5, len(sem_metrics.get("bi_encoder_chunks", [1])))
        sem_ce_avg = sum(sem_metrics.get("cross_encoder_chunks", [])) / max(1, len(sem_metrics.get("cross_encoder_chunks", [1])))

        report.append(f"   **Semantic:**")
        report.append(f"     - Bi-encoder distance: {sem_bi_avg:.4f}")
        report.append(f"     - Cross-encoder score: {sem_ce_avg:.4f}")
        report.append(f"     - Latency: {sem_q['latency_ms']}ms")
        report.append(f"     - Citations: {sem_q['citations_count']}")

        # Character metrics
        char_metrics = char_q.get("retrieval_metrics", {})
        char_bi_avg = sum(char_metrics.get("bi_encoder_chunks", [])[:5]) / min(5, len(char_metrics.get("bi_encoder_chunks", [1])))
        char_ce_avg = sum(char_metrics.get("cross_encoder_chunks", [])) / max(1, len(char_metrics.get("cross_encoder_chunks", [1])))

        report.append(f"\n   **Character:**")
        report.append(f"     - Bi-encoder distance: {char_bi_avg:.4f}")
        report.append(f"     - Cross-encoder score: {char_ce_avg:.4f}")
        report.append(f"     - Latency: {char_q['latency_ms']}ms")
        report.append(f"     - Citations: {char_q['citations_count']}")

        # Winner
        winner = "Semantic" if sem_ce_avg > char_ce_avg else "Character"
        report.append(f"\n   **Winner:** {winner} (based on cross-encoder score)")
        report.append("")

    # Save report
    report_text = "\n".join(report)
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(report_text)

    print(f"[REPORT] Comparison report saved to: {output_file}\n")
    print(report_text)


def main():
    """Main evaluation workflow"""
    print("\nStarting Chunking Strategy Evaluation\n")

    # Create output directory
    eval_dir = Path("data/evaluation")
    eval_dir.mkdir(exist_ok=True)

    # Check current strategy
    current_strategy = os.getenv("CHUNKING_STRATEGY", "semantic").lower()
    print(f"Current strategy: {current_strategy}")

    # Test semantic chunking
    print("\n[1] Testing SEMANTIC chunking...")
    if current_strategy != "semantic":
        print("[WARNING] Please set CHUNKING_STRATEGY=semantic in .env and restart API")
        print("   Then run this script again.")
        return

    semantic_output = eval_dir / f"semantic_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    semantic_results = evaluate_chunking_strategy("semantic", semantic_output)

    # Prompt to switch to character chunking
    print("\n" + "="*80)
    print("⚠️  Please switch to CHARACTER chunking:")
    print("   1. Edit .env: CHUNKING_STRATEGY=character")
    print("   2. Restart API: docker compose restart api")
    print("   3. Press ENTER to continue...")
    print("="*80)
    input()

    # Test character chunking
    print("\n[2] Testing CHARACTER chunking...")
    character_output = eval_dir / f"character_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    character_results = evaluate_chunking_strategy("character", character_output)

    # Generate comparison report
    print("\n[3] Generating comparison report...")
    report_output = eval_dir / f"chunking_comparison_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    generate_comparison_report(semantic_results, character_results, report_output)

    print("\n[DONE] Evaluation complete!")
    print(f"\nResults:")
    print(f"  - Semantic: {semantic_output}")
    print(f"  - Character: {character_output}")
    print(f"  - Report: {report_output}")


if __name__ == "__main__":
    main()
