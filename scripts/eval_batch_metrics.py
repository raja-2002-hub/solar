#!/usr/bin/env python3
"""
Batch Evaluate Queries with Multiple RAGAS Metrics
Supports: faithfulness, answer_relevancy, context_precision, context_recall
Usage: python eval_batch_metrics.py [metric_name] [limit]
"""

import sys
import json
import pandas as pd
from pathlib import Path
from typing import List
from datetime import datetime
import time

# Add src to path
sys.path.append(str(Path(__file__).parent.parent / "src"))

from solara_ds.adapters.bedrock.bedrock import chat as bedrock_chat
from solara_ds.rag_chain import answer as rag_answer

# RAGAS imports
from ragas import evaluate, SingleTurnSample, EvaluationDataset
from ragas.metrics import (
    faithfulness,
    answer_relevancy,
    context_precision,
    context_recall,
)
from ragas.llms import LangchainLLMWrapper
from ragas.embeddings import LangchainEmbeddingsWrapper
from langchain_core.language_models.llms import LLM
from langchain_community.embeddings import HuggingFaceEmbeddings
from typing import Optional, Any

# Configuration
DATASET_CSV = Path("data/eval/ragas_evaluation_dataset_with_hospital_id.csv")
DELAY_BETWEEN_QUERIES = 2  # seconds

# Metric definitions with descriptions
AVAILABLE_METRICS = {
    "faithfulness": {
        "metric": faithfulness,
        "description": "Measures if the answer is factually grounded in the retrieved contexts",
        "requires_ground_truth": True,
        "log_suffix": "faithfulness"
    },
    "answer_relevancy": {
        "metric": answer_relevancy,
        "description": "Measures how relevant the answer is to the query",
        "requires_ground_truth": False,
        "log_suffix": "answer_relevancy"
    },
    "context_precision": {
        "metric": context_precision,
        "description": "Measures how relevant the retrieved contexts are to the query",
        "requires_ground_truth": True,
        "log_suffix": "context_precision"
    },
    "context_recall": {
        "metric": context_recall,
        "description": "Measures how much of the ground truth is covered by retrieved contexts",
        "requires_ground_truth": True,
        "log_suffix": "context_recall"
    }
}


class ClaudeLLM(LLM):
    """LangChain LLM wrapper for Claude Sonnet 4.5 via Bedrock"""

    max_tokens: int = 2048
    temperature: float = 0.0
    model_id: str = "au.anthropic.claude-sonnet-4-5-20250929-v1:0"

    def _call(
        self,
        prompt: str,
        stop: Optional[List[str]] = None,
        run_manager=None,
        **kwargs: Any,
    ) -> str:
        """Call Claude Sonnet 4.5 via Bedrock with enhanced output handling"""
        try:
            system_instruction = """You are a precise JSON output generator for evaluation tasks.
CRITICAL RULES:
- Output ONLY valid JSON, nothing else
- No markdown code blocks (no ```)
- No explanatory text before or after JSON
- Follow the exact schema requested
- Use double quotes for strings
- Boolean values must be lowercase: true/false (not True/False)

"""
            needs_strict_format = any(keyword in prompt.lower() for keyword in
                ['json', 'format:', 'output:', 'list', '[]', '{}', 'array'])

            if needs_strict_format:
                enhanced_prompt = system_instruction + prompt + "\n\nREMEMBER: Output ONLY the JSON object. No explanations."
            else:
                enhanced_prompt = prompt

            messages = [{"role": "user", "content": enhanced_prompt}]
            response = bedrock_chat(
                messages=messages,
                model=self.model_id,
                max_tokens=self.max_tokens,
                temperature=self.temperature
            )

            output = response.get("text", "").strip()

            # Aggressive cleaning
            import re

            if "```" in output:
                match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', output, re.DOTALL)
                if match:
                    output = match.group(1).strip()

            prefixes = [
                "Here's the output:", "Here is the output:", "Here's the JSON:",
                "Here is the JSON:", "Output:", "Result:", "Answer:",
                "The output is:", "The JSON is:"
            ]
            for prefix in prefixes:
                if output.lower().startswith(prefix.lower()):
                    output = output[len(prefix):].strip()
                    break

            if '{' in output or '[' in output:
                brace_idx = output.find('{')
                bracket_idx = output.find('[')

                start_idx = -1
                if brace_idx != -1 and bracket_idx != -1:
                    start_idx = min(brace_idx, bracket_idx)
                elif brace_idx != -1:
                    start_idx = brace_idx
                elif bracket_idx != -1:
                    start_idx = bracket_idx

                if start_idx > 0:
                    output = output[start_idx:]

            if '}' in output or ']' in output:
                last_brace = output.rfind('}')
                last_bracket = output.rfind(']')
                end_idx = max(last_brace, last_bracket)
                if end_idx > 0:
                    output = output[:end_idx + 1]

            return output

        except Exception as e:
            print(f"Claude API call failed: {e}")
            import traceback
            traceback.print_exc()
            return ""

    @property
    def _llm_type(self) -> str:
        return "claude_bedrock"


def setup_ragas():
    """Initialize RAGAS with Claude Sonnet 4.5 LLM and embeddings"""
    print("Setting up RAGAS with Claude Sonnet 4.5 (Bedrock)...")

    try:
        test_response = bedrock_chat(
            messages=[{"role": "user", "content": "Hello"}],
            model="au.anthropic.claude-sonnet-4-5-20250929-v1:0",
            max_tokens=10,
            temperature=0.0
        )
        print("Claude Sonnet 4.5 connection successful")
    except Exception as e:
        print(f"Failed to connect to Claude: {e}")
        return None, None

    llm = ClaudeLLM(max_tokens=2048, temperature=0.0)
    ragas_llm = LangchainLLMWrapper(llm)

    embeddings = HuggingFaceEmbeddings(model_name='all-MiniLM-L6-v2')
    ragas_embeddings = LangchainEmbeddingsWrapper(embeddings)

    print("RAGAS setup complete")
    return ragas_llm, ragas_embeddings


def call_rag_pipeline_direct(question: str, k: int = 20, hospital_id: str = None) -> dict:
    """Call the RAG pipeline directly to get answer AND actual chunk content"""
    try:
        context = {"k": k}
        if hospital_id:
            context["hospital_id"] = hospital_id
        result = rag_answer(query=question, context=context)

        answer = result.get("answer", "")
        citations = result.get("citations", [])

        from solara_ds.retrieval import retrieve_topk

        retrieved_chunks = retrieve_topk(question, k=k, filters={})

        all_chunks_text = []
        for doc_meta, chunk in retrieved_chunks:
            chunk_text = chunk.get("text", "") or chunk.get("content", "")
            if chunk_text:
                all_chunks_text.append(chunk_text.strip())

        # Pass chunks as separate list items (not concatenated) for proper RAGAS evaluation
        contexts = all_chunks_text if all_chunks_text else []

        return {
            "answer": answer,
            "contexts": contexts,
            "citations": citations,
            "full_response": result
        }

    except Exception as e:
        print(f"RAG pipeline call failed: {e}")
        import traceback
        traceback.print_exc()
        return None


def evaluate_query_with_metric(question: str, answer: str, contexts: List[str],
                                ground_truth: str, llm, embeddings, metric_name: str):
    """Evaluate a single query with specified RAGAS metric"""
    try:
        metric_config = AVAILABLE_METRICS[metric_name]
        metric = metric_config["metric"]

        sample = SingleTurnSample(
            user_input=question,
            response=answer,
            retrieved_contexts=contexts,
            reference=ground_truth if metric_config["requires_ground_truth"] else None
        )

        dataset = EvaluationDataset(samples=[sample])

        result = evaluate(
            dataset=dataset,
            metrics=[metric],
            llm=llm,
            embeddings=embeddings,
        )

        if hasattr(result, 'to_pandas'):
            df = result.to_pandas()
            scores = df.to_dict('records')[0] if len(df) > 0 else {}
        else:
            scores = {}
            if hasattr(result, metric_name):
                scores[metric_name] = getattr(result, metric_name)
            elif isinstance(result.scores, dict):
                scores = result.scores

        score = scores.get(metric_name, 0.0)
        if isinstance(score, list):
            score = score[0] if len(score) > 0 else 0.0

        return score

    except Exception as e:
        print(f"RAGAS evaluation failed: {e}")
        import traceback
        traceback.print_exc()
        return None


def log_batch_results(results: List[dict], metric_name: str):
    """Log all batch evaluation results to file in pretty JSON format"""
    try:
        log_file = Path(f"data/eval/ragas_batch1_{AVAILABLE_METRICS[metric_name]['log_suffix']}.log")
        log_file.parent.mkdir(parents=True, exist_ok=True)

        with open(log_file, 'w', encoding='utf-8') as f:
            json.dump(results, f, ensure_ascii=False, indent=2)

        print(f"\nResults logged to: {log_file}")

    except Exception as e:
        print(f"Failed to log results: {e}")


def print_usage():
    """Print usage instructions"""
    print("="*70)
    print("RAGAS Batch Metrics Evaluator")
    print("="*70)
    print()
    print("Usage: python eval_batch_metrics.py [metric_name] [limit]")
    print()
    print("Available Metrics:")
    print("-"*70)
    for name, config in AVAILABLE_METRICS.items():
        print(f"  {name}")
        print(f"    {config['description']}")
        print(f"    Ground truth required: {config['requires_ground_truth']}")
        print()
    print("Examples:")
    print("  python eval_batch_metrics.py faithfulness       # All queries")
    print("  python eval_batch_metrics.py answer_relevancy 5 # First 5 queries")
    print("  python eval_batch_metrics.py context_precision  # All queries")
    print()


def main():
    """Main batch processing function"""
    # Parse command line arguments
    if len(sys.argv) < 2:
        print_usage()
        return

    metric_name = sys.argv[1].lower()

    if metric_name not in AVAILABLE_METRICS:
        print(f"Error: Unknown metric '{metric_name}'")
        print()
        print_usage()
        return

    print("="*70)
    print(f"RAGAS Batch Evaluator - {metric_name.upper()}")
    print("="*70)
    print(f"Metric: {AVAILABLE_METRICS[metric_name]['description']}")
    print("="*70)
    print()

    # Load dataset
    if not DATASET_CSV.exists():
        print(f"Dataset file not found: {DATASET_CSV}")
        return

    print(f"Loading dataset from: {DATASET_CSV}")
    df = pd.read_csv(DATASET_CSV)

    # Check for limit argument
    if len(sys.argv) > 2:
        try:
            limit = int(sys.argv[2])
            df = df.head(limit)
            print(f"TEST MODE: Limited to first {limit} queries")
        except ValueError:
            pass

    total_queries = len(df)
    print(f"Found {total_queries} queries to evaluate")
    print()

    # Setup RAGAS
    llm, embeddings = setup_ragas()
    if not llm or not embeddings:
        print("Failed to setup RAGAS")
        return

    # Process each query
    results = []
    start_time = time.time()

    for idx, row in df.iterrows():
        query_num = idx + 1
        question_id = row['question_id']
        question = row['question']
        ground_truth = row['ground_truth']

        # Extract hospital_id from CSV (handle NaN/empty values)
        hospital_id = row.get('hospital_id', '')
        if pd.isna(hospital_id):
            hospital_id = ''
        else:
            hospital_id = str(hospital_id).strip()

        print("="*70)
        print(f"[{query_num}/{total_queries}] Processing: {question_id}")
        print("="*70)
        print(f"Query: {question[:100]}...")
        if hospital_id:
            print(f"Hospital ID: {hospital_id}")
        print()

        try:
            # Get RAG response with hospital_id if available
            rag_result = call_rag_pipeline_direct(question, hospital_id=hospital_id if hospital_id else None)

            if not rag_result:
                print(f"Failed to get RAG response for {question_id}")
                results.append({
                    "question_id": question_id,
                    "query": question,
                    "status": "error",
                    "error": "RAG pipeline failed",
                    "timestamp": datetime.now().isoformat()
                })
                continue

            # Evaluate with specified metric
            score = evaluate_query_with_metric(
                question=question,
                answer=rag_result['answer'],
                contexts=rag_result['contexts'],
                ground_truth=ground_truth,
                llm=llm,
                embeddings=embeddings,
                metric_name=metric_name
            )

            if score is None:
                print(f"Failed to evaluate {question_id}")
                results.append({
                    "question_id": question_id,
                    "query": question,
                    "status": "error",
                    "error": "RAGAS evaluation failed",
                    "timestamp": datetime.now().isoformat()
                })
                continue

            # Store result
            result_entry = {
                "question_id": question_id,
                "query": question,
                "ground_truth": ground_truth,
                "hospital_id": hospital_id if hospital_id else None,
                "generated_answer": rag_result['answer'],
                "citations": rag_result.get('citations', []),
                "retrieved_contexts": rag_result['contexts'],
                "ragas_scores": {
                    metric_name: score
                },
                "status": "success",
                "timestamp": datetime.now().isoformat(),
                "model": "Claude Sonnet 4.5 (au.anthropic.claude-sonnet-4-5-20250929-v1:0)"
            }
            results.append(result_entry)

            print(f"{metric_name}: {score:.3f}")
            print(f"Status: SUCCESS")
            print()

            # Save intermediate results
            log_batch_results(results, metric_name)

            # Delay to avoid throttling
            if query_num < total_queries:
                print(f"Waiting {DELAY_BETWEEN_QUERIES}s before next query...")
                time.sleep(DELAY_BETWEEN_QUERIES)
                print()

        except Exception as e:
            print(f"Error processing {question_id}: {e}")
            import traceback
            traceback.print_exc()
            results.append({
                "question_id": question_id,
                "query": question,
                "status": "error",
                "error": str(e),
                "timestamp": datetime.now().isoformat()
            })

    # Final summary
    elapsed_time = time.time() - start_time
    success_count = sum(1 for r in results if r.get('status') == 'success')
    error_count = sum(1 for r in results if r.get('status') == 'error')

    print("="*70)
    print("BATCH EVALUATION COMPLETE")
    print("="*70)
    print(f"Metric: {metric_name}")
    print(f"Total queries: {total_queries}")
    print(f"Successful: {success_count}")
    print(f"Failed: {error_count}")
    print(f"Time elapsed: {elapsed_time/60:.1f} minutes")
    print()

    if success_count > 0:
        avg_score = sum(r['ragas_scores'][metric_name]
                       for r in results if r.get('status') == 'success') / success_count
        print(f"Average {metric_name}: {avg_score:.3f}")

    print()
    print(f"Results saved to: data/eval/ragas_batch1_{AVAILABLE_METRICS[metric_name]['log_suffix']}.log")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nBatch evaluation cancelled by user")
    except Exception as e:
        print(f"\nUnexpected error: {e}")
        import traceback
        traceback.print_exc()
