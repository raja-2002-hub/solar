#!/usr/bin/env python3
"""
Evaluate a Single Query with RAGAS Metrics
Uses Claude Sonnet 4.5 via Bedrock for LLM-based evaluation
Displays results in CLI for manual inspection
"""

import sys
import json
import requests
from pathlib import Path
from typing import Optional

# Add src to path
sys.path.append(str(Path(__file__).parent.parent / "src"))

from solara_ds.adapters.bedrock.bedrock import chat as bedrock_chat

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
from typing import List, Any

# Configuration
API_URL = "http://localhost:8000/ai/answer"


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
        """Call Claude Sonnet 4.5 via Bedrock"""
        try:
            # Debug mode for troubleshooting
            import os
            debug_mode = os.getenv("RAGAS_DEBUG", "false").lower() in ["true", "1"]

            if debug_mode:
                print(f"\n🔍 RAGAS PROMPT (first 200 chars): {prompt[:200]}...")

            messages = [{"role": "user", "content": prompt}]
            response = bedrock_chat(
                messages=messages,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                model=self.model_id
            )

            output = response.get("text", "").strip()

            if debug_mode:
                print(f"🔍 CLAUDE OUTPUT (first 200 chars): {output[:200]}...")

            return output

        except Exception as e:
            print(f"❌ Claude API call failed: {e}")
            import traceback
            traceback.print_exc()
            return ""

    @property
    def _llm_type(self) -> str:
        return "claude_bedrock"


def setup_ragas():
    """Initialize RAGAS with Claude Sonnet 4.5 LLM and embeddings"""
    print("🔧 Setting up RAGAS with Claude Sonnet 4.5 (Bedrock)...")

    # Test Claude connection
    try:
        test_response = bedrock_chat(
            messages=[{"role": "user", "content": "Hello"}],
            max_tokens=10,
            temperature=0.0,
            model="au.anthropic.claude-sonnet-4-5-20250929-v1:0"
        )
        print("✅ Claude Sonnet 4.5 connection successful")
    except Exception as e:
        print(f"❌ Failed to connect to Claude: {e}")
        return None, None

    # Create LLM wrapper
    llm = ClaudeLLM(max_tokens=2048, temperature=0.0)
    ragas_llm = LangchainLLMWrapper(llm)

    # Create embeddings wrapper
    embeddings = HuggingFaceEmbeddings(model_name='all-MiniLM-L6-v2')
    ragas_embeddings = LangchainEmbeddingsWrapper(embeddings)

    print("✅ RAGAS setup complete")
    return ragas_llm, ragas_embeddings


def call_rag_api(question: str, k: int = 4) -> dict:
    """Call the RAG API to get answer and contexts"""
    print(f"\n🔍 Querying RAG system...")
    print(f"   Question: {question}")
    print(f"   k={k}")

    try:
        payload = {"query": question, "k": k}
        response = requests.post(API_URL, json=payload, timeout=60)

        if response.status_code != 200:
            print(f"❌ API returned status {response.status_code}")
            return None

        result = response.json()

        # Extract information
        answer = result.get("answer", "")
        citations = result.get("citations", [])

        # Parse contexts from citations
        contexts = []
        for citation in citations:
            if isinstance(citation, str):
                # Extract the first line (title) as context
                title = citation.split('\n')[0]
                contexts.append(title)

        print(f"✅ RAG API response received")
        print(f"   Answer length: {len(answer)} chars")
        print(f"   Contexts retrieved: {len(contexts)}")

        return {
            "answer": answer,
            "contexts": contexts,
            "full_response": result
        }

    except Exception as e:
        print(f"❌ RAG API call failed: {e}")
        return None


def evaluate_query(
    question: str,
    answer: str,
    contexts: List[str],
    ground_truth: str,
    llm,
    embeddings
):
    """Evaluate a single query with RAGAS metrics"""

    print("\n" + "="*70)
    print("📊 RAGAS EVALUATION")
    print("="*70)

    # Check if this is a guardrail response (no real answer)
    guardrail_phrases = [
        "I cannot provide medical advice",
        "Please consult your doctor",
        "I'm not able to provide",
        "I cannot give you"
    ]

    is_guardrail = any(phrase.lower() in answer.lower() for phrase in guardrail_phrases)

    if is_guardrail or not contexts:
        print("⚠️  This appears to be a guardrail/blocked response")
        print("   RAGAS metrics may not be meaningful for safety responses")
        print()

    # Create RAGAS sample
    sample = SingleTurnSample(
        user_input=question,
        response=answer,
        retrieved_contexts=contexts,
        reference=ground_truth
    )

    # Wrap in EvaluationDataset
    dataset = EvaluationDataset(samples=[sample])

    # Evaluate with RAGAS
    print("🔄 Running RAGAS evaluation (this may take 30-60 seconds)...")
    print("   Using Claude Sonnet 4.5 via Bedrock for LLM-based metrics")
    print()

    try:
        result = evaluate(
            dataset=dataset,
            metrics=[
                faithfulness,
                answer_relevancy,
                context_precision,
                context_recall,
            ],
            llm=llm,
            embeddings=embeddings,
        )

        # Extract scores from RAGAS 0.3.7 result
        # result is an EvaluationResult object with a .scores attribute
        # Convert to dict for easier access
        if hasattr(result, 'to_pandas'):
            # If result has to_pandas method, use it
            df = result.to_pandas()
            scores = df.to_dict('records')[0] if len(df) > 0 else {}
        else:
            # Otherwise, try to access scores directly
            scores = {}
            for metric_name in ['faithfulness', 'answer_relevancy', 'context_precision', 'context_recall']:
                if hasattr(result, metric_name):
                    scores[metric_name] = getattr(result, metric_name)
                elif isinstance(result.scores, dict):
                    scores = result.scores
                    break

        print("✅ Evaluation complete!")
        print()
        print("="*70)
        print("📈 RESULTS")
        print("="*70)
        print()

        # Display each metric with explanation
        faithfulness_score = scores.get('faithfulness', 0.0)
        if isinstance(faithfulness_score, list):
            faithfulness_score = faithfulness_score[0] if len(faithfulness_score) > 0 else 0.0

        print("1️⃣  FAITHFULNESS (Factual Accuracy)")
        print(f"   Score: {faithfulness_score:.3f}")
        print("   Measures: Is the answer factually grounded in the retrieved contexts?")
        print("   Range: 0.0 (not grounded) to 1.0 (fully grounded)")
        print()

        answer_relevancy_score = scores.get('answer_relevancy', 0.0)
        if isinstance(answer_relevancy_score, list):
            answer_relevancy_score = answer_relevancy_score[0] if len(answer_relevancy_score) > 0 else 0.0

        print("2️⃣  ANSWER RELEVANCY (Query Relevance)")
        print(f"   Score: {answer_relevancy_score:.3f}")
        print("   Measures: Does the answer address the original question?")
        print("   Range: 0.0 (not relevant) to 1.0 (highly relevant)")
        print()

        context_precision_score = scores.get('context_precision', 0.0)
        if isinstance(context_precision_score, list):
            context_precision_score = context_precision_score[0] if len(context_precision_score) > 0 else 0.0

        print("3️⃣  CONTEXT PRECISION (Retrieval Accuracy)")
        print(f"   Score: {context_precision_score:.3f}")
        print("   Measures: Are the retrieved contexts relevant to the question?")
        print("   Range: 0.0 (irrelevant) to 1.0 (all relevant)")
        print()

        context_recall_score = scores.get('context_recall', 0.0)
        if isinstance(context_recall_score, list):
            context_recall_score = context_recall_score[0] if len(context_recall_score) > 0 else 0.0

        print("4️⃣  CONTEXT RECALL (Coverage)")
        print(f"   Score: {context_recall_score:.3f}")
        print("   Measures: Did we retrieve all necessary information?")
        print("   Range: 0.0 (incomplete) to 1.0 (complete coverage)")
        print()

        print("="*70)
        print("💡 INTERPRETATION")
        print("="*70)
        print()

        avg_score = (faithfulness_score + answer_relevancy_score +
                    context_precision_score + context_recall_score) / 4

        print(f"Average Score: {avg_score:.3f}")
        print()

        if avg_score >= 0.8:
            print("✅ Excellent: System performed very well on all metrics")
        elif avg_score >= 0.6:
            print("⚠️  Good: System performed adequately, some improvement possible")
        elif avg_score >= 0.4:
            print("⚠️  Fair: System needs improvement on several metrics")
        else:
            print("❌ Poor: System requires significant improvement")

        print()
        print("="*70)

        return scores

    except Exception as e:
        print(f"❌ RAGAS evaluation failed: {e}")
        import traceback
        traceback.print_exc()
        return None


def main():
    """Main CLI interface"""
    print("="*70)
    print("🎯 RAGAS Single Query Evaluator")
    print("="*70)
    print()

    # Get query from user
    if len(sys.argv) > 1:
        question = " ".join(sys.argv[1:])
    else:
        print("Enter your query (or press Ctrl+C to exit):")
        question = input("❓ Query: ").strip()

    if not question:
        print("❌ No query provided")
        return

    # Get ground truth from user
    print()
    print("Enter the expected/correct answer (ground truth):")
    print("(This is what you believe the correct answer should be)")
    ground_truth = input("✅ Ground Truth: ").strip()

    if not ground_truth:
        print("⚠️  No ground truth provided, using question as fallback")
        ground_truth = question

    # Setup RAGAS
    llm, embeddings = setup_ragas()
    if not llm or not embeddings:
        print("❌ Failed to setup RAGAS")
        return

    # Call RAG API
    rag_result = call_rag_api(question)
    if not rag_result:
        print("❌ Failed to get RAG response")
        return

    # Display RAG response
    print()
    print("="*70)
    print("📝 RAG SYSTEM RESPONSE")
    print("="*70)
    print()
    print(f"Answer: {rag_result['answer'][:500]}...")
    print()
    print(f"Contexts ({len(rag_result['contexts'])}):")
    for i, ctx in enumerate(rag_result['contexts'][:5], 1):
        print(f"  {i}. {ctx[:80]}...")
    print()

    # Evaluate
    evaluate_query(
        question=question,
        answer=rag_result['answer'],
        contexts=rag_result['contexts'],
        ground_truth=ground_truth,
        llm=llm,
        embeddings=embeddings
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n👋 Evaluation cancelled by user")
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        import traceback
        traceback.print_exc()
