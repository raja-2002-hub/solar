# Chunking Strategy Evaluation Guide

## Overview

This document explains how to evaluate semantic chunking vs character-based chunking performance.

## Evaluation Script

**Location:** `scripts/evaluate_chunking.py`

**Usage:**

```bash
# With semantic chunking (CHUNKING_STRATEGY=semantic in .env)
python scripts/evaluate_chunking.py

# Follow prompts to switch to character chunking and re-run
```

## Test Queries

The evaluation tests 10 diverse queries covering:

1. **Definitional queries** (3)

   - "What is chemotherapy?"
   - "What is radiation therapy?"
   - "What is immunotherapy?"

2. **Side effects/mechanism queries** (2)

   - "What are the side effects of chemotherapy?"
   - "How does radiation therapy work?"

3. **Specific treatment queries** (2)

   - "What is brachytherapy?"
   - "What is palliative care?"

4. **Cancer-specific queries** (2)

   - "What are the symptoms of lung cancer?"
   - "How is breast cancer treated?"

5. **Comparison query** (1)
   - "What is the difference between chemotherapy and radiation therapy?"

## Key Metrics

### 1. Bi-Encoder Distance (Lower is Better)

- **What it measures:** Semantic similarity between query and chunks in embedding space
- **Range:** 0.0 to 2.0 (typically 0.2 to 0.8 for good matches)
- **Interpretation:**
  - < 0.3: Excellent match
  - 0.3-0.5: Good match
  - 0.5-0.7: Fair match
  - > 0.7: Poor match

**Example from logs:**

```
[1] doc_id: cancer-council-booklet-understanding-chemotherapy
    bi-encoder distance: 0.24362628199897385  # Excellent!
```

### 2. Cross-Encoder Score (Higher is Better)

- **What it measures:** Fine-grained relevance after reranking
- **Range:** -10 to +10 (typically -5 to +8)
- **Interpretation:**
  - > 5.0: Highly relevant
  - 3.0-5.0: Relevant
  - 1.0-3.0: Somewhat relevant
  - < 1.0: Not very relevant
  - < 0: Poor match

**Example from logs:**

```
[1] doc_id: cancer-council-booklet-understanding-chemotherapy
    cross-encoder score: 7.17207670211792  # Highly relevant!
```

### 3. Response Quality

- **Length:** Sufficient detail (150-350 chars typically good)
- **Citations:** Number of sources cited (3-4 ideal)
- **Latency:** Response time in milliseconds

### 4. Chunk Count

- **Retrieved:** Number of chunks from bi-encoder (ideally 20)
- **Reranked:** Number of chunks after cross-encoder (fixed at 4)
