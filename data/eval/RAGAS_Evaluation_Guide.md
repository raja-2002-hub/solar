# RAGAS Evaluation Scripts Guide

## Evaluation Scripts

### 1. eval_batch_metrics.py
Comprehensive RAGAS evaluation script that supports multiple metrics. This is the primary script for running RAGAS evaluations on the entire dataset.

**Features:**
- Supports 4 RAGAS metrics: faithfulness, answer_relevancy, context_precision, context_recall
- Processes all 51 queries from the evaluation dataset
- Uses Claude Sonnet 4.5 via AWS Bedrock for LLM-based evaluation
- Automatically handles AWS throttling with retry logic
- Logs results to individual metric-specific files
- Passes retrieved chunks as separate list items (not concatenated)
- Includes hospital_id parameter for hospital-scoped queries

### 2. eval_batch_queries.py
Simplified batch evaluation script focused on faithfulness metric only. Used for testing and quick evaluations.

**Features:**
- Evaluates faithfulness metric only
- Processes all queries or a specified limit
- Same AWS Bedrock integration as eval_batch_metrics.py
- Useful for testing changes before running full evaluation

---

## Running the Scripts

### Prerequisites
Ensure Docker containers are running and dependencies are installed:
```bash
docker compose up -d
```

### Running eval_batch_metrics.py

**Evaluate Faithfulness (all 51 queries):**
```bash
docker compose exec api python scripts/eval_batch_metrics.py faithfulness
```

**Evaluate Answer Relevancy (all 51 queries):**
```bash
docker compose exec api python scripts/eval_batch_metrics.py answer_relevancy
```

**Evaluate Context Precision (all 51 queries):**
```bash
docker compose exec api python scripts/eval_batch_metrics.py context_precision
```

**Evaluate Context Recall (all 51 queries):**
```bash
docker compose exec api python scripts/eval_batch_metrics.py context_recall
```

**Evaluate with Limited Queries (for testing):**
```bash
docker compose exec api python scripts/eval_batch_metrics.py faithfulness 2
```

### Running eval_batch_queries.py

**Evaluate Faithfulness (all queries):**
```bash
docker compose exec api python scripts/eval_batch_queries.py
```

**Evaluate with Limited Queries:**
```bash
docker compose exec api python scripts/eval_batch_queries.py 5
```

---

## Output Files

All evaluation results are saved to `data/eval/` directory:

- `ragas_batch1_faithfulness.log` - Faithfulness evaluation results
- `ragas_batch1_answer_relevancy.log` - Answer relevancy evaluation results
- `ragas_batch1_context_precision.log` - Context precision evaluation results
- `ragas_batch1_context_recall.log` - Context recall evaluation results

Each log file contains JSON entries with:
- question_id
- query
- ground_truth
- generated_answer
- citations
- retrieved_contexts
- ragas_scores
- status
- timestamp

---

## Running in Background

For long-running evaluations (2-2.5 hours), run in background:

```bash
docker compose exec api python scripts/eval_batch_metrics.py faithfulness &
```

Monitor progress by checking log file:
```bash
tail -f data/eval/ragas_batch1_faithfulness.log
```

Count completed queries:
```bash
grep -c '"question_id"' data/eval/ragas_batch1_faithfulness.log
```

---

## Important Notes

- Each full evaluation takes approximately 2-2.5 hours for 51 queries
- Scripts automatically handle AWS Bedrock throttling (429 errors)
- Average time per query: 2-3 minutes including delays
- Some queries may return NaN due to RAGAS output parsing failures (8-24% rate)
- Scripts require the dataset CSV at `data/eval/ragas_evaluation_dataset_with_hospital_id.csv`
- Results include detailed retrieved contexts for analysis
