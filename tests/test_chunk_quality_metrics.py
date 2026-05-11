#!/usr/bin/env python3
"""
Comprehensive Chunk Quality Evaluation Framework

This module evaluates chunk quality across 5 key dimensions:

1. COMPLETENESS SCORE (0-100):
   - Checks if chunks are syntactically complete
   - Verifies capital letter start, punctuation end, minimum word count
   - Validates balanced parentheses/quotes

2. COHERENCE SCORE (0-100):
   - Measures semantic similarity between consecutive sentences
   - Uses sentence-transformers to compute sentence embeddings
   - Calculates mean cosine similarity as coherence indicator

3. INFORMATION DENSITY SCORE (0-100):
   - Ratio of domain-specific (medical) keywords vs stopwords
   - Uses spaCy NER to count medical entities
   - Higher score = more informative content

4. SELF-SUFFICIENCY SCORE (0-100):
   - Checks for unresolved pronouns at chunk start
   - Verifies topic introduction in first sentence
   - Ensures chunk can stand alone without context

5. LENGTH APPROPRIATENESS SCORE (0-100):
   - Evaluates if chunk length is optimal (50-600 words)
   - Penalizes chunks that are too short or too long
   - Uses sigmoid function for smooth scoring

LIBRARIES USED:
- sentence-transformers: For semantic similarity (coherence)
- spaCy: For NER and linguistic analysis
- numpy: For numerical computations
- psycopg: For database access
- re: For pattern matching

USAGE:
    # Run evaluation on all chunks in database
    python tests/test_chunk_quality_metrics.py

    # Or run with pytest
    pytest tests/test_chunk_quality_metrics.py -v -s

    # Export results to JSON
    python tests/test_chunk_quality_metrics.py --export results.json
"""

import os
import sys
import re
import json
import logging
import argparse
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional
from collections import Counter
import numpy as np

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# === DEPENDENCY IMPORTS WITH FALLBACKS ===

# Database
try:
    import psycopg
    from psycopg.rows import dict_row
    PSYCOPG_AVAILABLE = True
except ImportError:
    PSYCOPG_AVAILABLE = False
    logger.warning("psycopg not available - database features disabled")

# Sentence transformers for coherence scoring
try:
    from sentence_transformers import SentenceTransformer
    SENTENCE_TRANSFORMERS_AVAILABLE = True
except ImportError:
    SENTENCE_TRANSFORMERS_AVAILABLE = False
    logger.warning("sentence-transformers not available - coherence scoring disabled")

# spaCy for NER and linguistic analysis
try:
    import spacy
    SPACY_AVAILABLE = True
    # Try to load the model
    try:
        _nlp = spacy.load("en_core_web_sm")
        SPACY_MODEL_AVAILABLE = True
    except OSError:
        _nlp = None
        SPACY_MODEL_AVAILABLE = False
        logger.warning("spaCy model 'en_core_web_sm' not found. Install with: python -m spacy download en_core_web_sm")
except ImportError:
    SPACY_AVAILABLE = False
    SPACY_MODEL_AVAILABLE = False
    _nlp = None
    logger.warning("spaCy not available - NER features disabled")

# NLTK for sentence tokenization (fallback)
try:
    import nltk
    from nltk.tokenize import sent_tokenize
    try:
        nltk.data.find('tokenizers/punkt')
    except LookupError:
        try:
            nltk.download('punkt', quiet=True)
        except:
            pass
    NLTK_AVAILABLE = True
except ImportError:
    NLTK_AVAILABLE = False
    logger.warning("NLTK not available - will use regex fallback for sentence splitting")

# DB helper
try:
    from src.solara_ds.db_guard import get_db_url
    DB_GUARD_AVAILABLE = True
except ImportError:
    DB_GUARD_AVAILABLE = False


# === CONSTANTS ===

# Medical/healthcare domain keywords (expand as needed)
MEDICAL_KEYWORDS = {
    'patient', 'treatment', 'diagnosis', 'symptoms', 'medical', 'clinical', 'hospital',
    'care', 'health', 'disease', 'therapy', 'medication', 'procedure', 'physician',
    'nurse', 'surgery', 'condition', 'emergency', 'admission', 'discharge', 'protocol',
    'guideline', 'assessment', 'intervention', 'outcome', 'prognosis', 'pathology',
    'infection', 'prevention', 'screening', 'diagnostic', 'therapeutic', 'pharmaceutical',
    'dosage', 'adverse', 'contraindication', 'indication', 'chronic', 'acute',
    'pediatric', 'geriatric', 'oncology', 'cardiology', 'neurology', 'radiology',
    'laboratory', 'specimen', 'blood', 'pressure', 'heart', 'respiratory', 'cardiac',
    'pulmonary', 'renal', 'hepatic', 'mental', 'psychiatric', 'trauma', 'wound',
    'pain', 'anesthesia', 'icu', 'er', 'operating', 'room', 'department', 'unit'
}

# Common English stopwords
STOPWORDS = {
    'a', 'an', 'and', 'are', 'as', 'at', 'be', 'by', 'for', 'from', 'has', 'he',
    'in', 'is', 'it', 'its', 'of', 'on', 'that', 'the', 'to', 'was', 'will', 'with',
    'or', 'but', 'not', 'this', 'can', 'may', 'should', 'would', 'could', 'been',
    'have', 'had', 'they', 'their', 'there', 'were', 'been', 'being', 'do', 'does'
}

# Unresolved pronouns that indicate lack of context
UNRESOLVED_PRONOUNS = {
    'it', 'they', 'them', 'their', 'these', 'those', 'this', 'that', 'he', 'she', 'him', 'her'
}


# === HELPER FUNCTIONS ===

def get_db_url_safe() -> str:
    """Get database URL with fallbacks."""
    if DB_GUARD_AVAILABLE:
        from src.solara_ds.db_guard import get_db_url
        return get_db_url()

    db_url = os.getenv("DATABASE_URL")
    if db_url:
        return db_url

    # Default fallback
    return "postgresql://raguser:ragpass@localhost:5432/rag"


def split_into_sentences(text: str) -> List[str]:
    """
    Split text into sentences using available libraries.

    Tries in order: spaCy -> NLTK -> regex fallback

    Args:
        text: Input text to split

    Returns:
        List of sentence strings
    """
    if not text or not text.strip():
        return []

    # Try spaCy first (most accurate)
    if SPACY_MODEL_AVAILABLE and _nlp:
        try:
            doc = _nlp(text)
            sentences = [sent.text.strip() for sent in doc.sents if sent.text.strip()]
            if sentences:
                return sentences
        except Exception as e:
            logger.debug(f"spaCy sentence split failed: {e}")

    # Try NLTK second
    if NLTK_AVAILABLE:
        try:
            sentences = [s.strip() for s in sent_tokenize(text) if s.strip()]
            if sentences:
                return sentences
        except Exception as e:
            logger.debug(f"NLTK sentence split failed: {e}")

    # Regex fallback (basic but works)
    # Split on sentence-ending punctuation followed by whitespace or end of string
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    return [s.strip() for s in sentences if s.strip()]


# === METRIC CALCULATORS ===

class ChunkQualityMetrics:
    """
    Calculates 5 quality metrics for text chunks.

    All scores are normalized to 0-100 range for easy comparison.
    """

    def __init__(self):
        """Initialize the metrics calculator with required models."""
        self.embedding_model = None
        if SENTENCE_TRANSFORMERS_AVAILABLE:
            try:
                logger.info("Loading sentence-transformers model for coherence scoring...")
                self.embedding_model = SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')
                logger.info("Model loaded successfully")
            except Exception as e:
                logger.error(f"Failed to load embedding model: {e}")

    def calculate_completeness_score(self, text: str) -> Dict[str, Any]:
        """
        Calculate completeness score (0-100).

        Checks:
        - Starts with capital letter (20 points)
        - Ends with punctuation (20 points)
        - Has minimum 30 words (30 points)
        - Balanced parentheses (15 points)
        - Balanced quotes (15 points)

        Args:
            text: Chunk text to evaluate

        Returns:
            Dict with score and detailed breakdown
        """
        if not text or not text.strip():
            return {'score': 0, 'details': {'error': 'Empty text'}}

        text = text.strip()
        score = 0
        details = {}

        # 1. Starts with capital letter (20 points)
        if text and text[0].isupper():
            score += 20
            details['starts_with_capital'] = True
        else:
            details['starts_with_capital'] = False

        # 2. Ends with punctuation (20 points)
        if text and text[-1] in '.!?;:':
            score += 20
            details['ends_with_punctuation'] = True
        else:
            details['ends_with_punctuation'] = False

        # 3. Minimum word count (30 points)
        words = text.split()
        word_count = len(words)
        details['word_count'] = word_count

        if word_count >= 30:
            score += 30
            details['meets_min_words'] = True
        elif word_count >= 15:
            # Partial credit for 15-29 words
            score += int(30 * (word_count / 30))
            details['meets_min_words'] = False
        else:
            details['meets_min_words'] = False

        # 4. Balanced parentheses (15 points)
        open_parens = text.count('(')
        close_parens = text.count(')')
        if open_parens == close_parens:
            score += 15
            details['balanced_parentheses'] = True
        else:
            details['balanced_parentheses'] = False
            details['paren_mismatch'] = abs(open_parens - close_parens)

        # 5. Balanced quotes (15 points)
        # Count both " and ' but don't mix them
        double_quotes = text.count('"')
        single_quotes = text.count("'")

        # Check if quotes are balanced (even count)
        double_balanced = (double_quotes % 2 == 0)
        single_balanced = (single_quotes % 2 == 0)

        if double_balanced and single_balanced:
            score += 15
            details['balanced_quotes'] = True
        else:
            details['balanced_quotes'] = False
            details['quote_imbalance'] = {
                'double_quotes': double_quotes,
                'single_quotes': single_quotes
            }

        return {'score': score, 'details': details}

    def calculate_coherence_score(self, text: str) -> Dict[str, Any]:
        """
        Calculate coherence score (0-100) using sentence similarity.

        Uses sentence-transformers to embed each sentence, then calculates
        mean cosine similarity between consecutive sentences.

        High coherence = sentences flow logically and discuss related topics.
        Low coherence = sentences are disjointed or topic shifts abruptly.

        Args:
            text: Chunk text to evaluate

        Returns:
            Dict with score and detailed breakdown
        """
        if not text or not text.strip():
            return {'score': 0, 'details': {'error': 'Empty text'}}

        if not self.embedding_model:
            return {'score': 0, 'details': {'error': 'Embedding model not available'}}

        sentences = split_into_sentences(text)

        if len(sentences) < 2:
            # Single sentence = perfect coherence by definition
            return {
                'score': 100,
                'details': {
                    'sentence_count': len(sentences),
                    'note': 'Single sentence chunk - max coherence by default'
                }
            }

        try:
            # Embed all sentences
            embeddings = self.embedding_model.encode(sentences, convert_to_numpy=True)

            # Calculate cosine similarity between consecutive sentences
            similarities = []
            for i in range(len(embeddings) - 1):
                # Cosine similarity = dot product of normalized vectors
                sim = np.dot(embeddings[i], embeddings[i + 1])
                # Convert to 0-1 range (cosine similarity is already -1 to 1, but embeddings are normalized)
                similarities.append(max(0, sim))  # Clip negative values

            # Mean similarity as coherence score
            mean_similarity = np.mean(similarities)

            # Convert to 0-100 scale
            score = int(mean_similarity * 100)

            return {
                'score': score,
                'details': {
                    'sentence_count': len(sentences),
                    'mean_similarity': float(mean_similarity),
                    'min_similarity': float(min(similarities)),
                    'max_similarity': float(max(similarities)),
                    'similarity_std': float(np.std(similarities))
                }
            }

        except Exception as e:
            logger.error(f"Coherence calculation failed: {e}")
            return {'score': 0, 'details': {'error': str(e)}}

    def calculate_information_density_score(self, text: str) -> Dict[str, Any]:
        """
        Calculate information density score (0-100).

        Combines:
        - Ratio of medical keywords to total words (50 points)
        - Ratio of content words to stopwords (30 points)
        - Count of medical named entities via spaCy NER (20 points)

        Args:
            text: Chunk text to evaluate

        Returns:
            Dict with score and detailed breakdown
        """
        if not text or not text.strip():
            return {'score': 0, 'details': {'error': 'Empty text'}}

        text_lower = text.lower()
        words = re.findall(r'\b\w+\b', text_lower)

        if not words:
            return {'score': 0, 'details': {'error': 'No words found'}}

        score = 0
        details = {}

        # 1. Medical keyword ratio (50 points)
        medical_word_count = sum(1 for word in words if word in MEDICAL_KEYWORDS)
        medical_ratio = medical_word_count / len(words)
        details['medical_word_count'] = medical_word_count
        details['medical_ratio'] = round(medical_ratio, 3)

        # Award points based on ratio (cap at 20% for max points)
        medical_score = min(50, int((medical_ratio / 0.20) * 50))
        score += medical_score

        # 2. Content vs stopword ratio (30 points)
        stopword_count = sum(1 for word in words if word in STOPWORDS)
        content_word_count = len(words) - stopword_count

        details['stopword_count'] = stopword_count
        details['content_word_count'] = content_word_count

        if stopword_count > 0:
            content_ratio = content_word_count / len(words)
            details['content_ratio'] = round(content_ratio, 3)

            # Award points (expect ~60% content words for max score)
            content_score = min(30, int((content_ratio / 0.60) * 30))
            score += content_score
        else:
            # All content words (rare but possible)
            score += 30
            details['content_ratio'] = 1.0

        # 3. Medical entity count via spaCy NER (20 points)
        entity_count = 0
        if SPACY_MODEL_AVAILABLE and _nlp:
            try:
                doc = _nlp(text[:1000])  # Limit to first 1000 chars for performance
                # Count entities that might be medical-related
                # Common medical entity types: PERSON (doctors), ORG (hospitals), GPE (locations), etc.
                entities = [ent for ent in doc.ents]
                entity_count = len(entities)
                details['entities'] = [{'text': ent.text, 'label': ent.label_} for ent in entities[:10]]

                # Award points (5+ entities = max points)
                entity_score = min(20, entity_count * 4)
                score += entity_score
            except Exception as e:
                logger.debug(f"Entity extraction failed: {e}")
                details['entity_error'] = str(e)
        else:
            details['entities'] = 'spaCy not available'

        details['entity_count'] = entity_count

        return {'score': score, 'details': details}

    def calculate_self_sufficiency_score(self, text: str) -> Dict[str, Any]:
        """
        Calculate self-sufficiency score (0-100).

        Checks:
        - First word is not an unresolved pronoun (40 points)
        - First sentence introduces a clear topic (30 points)
        - No dangling references without antecedents (30 points)

        Args:
            text: Chunk text to evaluate

        Returns:
            Dict with score and detailed breakdown
        """
        if not text or not text.strip():
            return {'score': 0, 'details': {'error': 'Empty text'}}

        text = text.strip()
        score = 0
        details = {}

        sentences = split_into_sentences(text)
        if not sentences:
            return {'score': 0, 'details': {'error': 'No sentences found'}}

        first_sentence = sentences[0]
        words = first_sentence.lower().split()

        # 1. First word is not an unresolved pronoun (40 points)
        first_word = words[0] if words else ""

        if first_word not in UNRESOLVED_PRONOUNS:
            score += 40
            details['clear_start'] = True
        else:
            details['clear_start'] = False
            details['problematic_first_word'] = first_word

        # 2. First sentence introduces a topic (30 points)
        # Heuristic: contains a noun/proper noun (check for capital letters or common nouns)
        # or is longer than 5 words (likely introduces context)
        has_topic_intro = len(words) > 5 or any(word[0].isupper() for word in words[1:] if word)

        if has_topic_intro:
            score += 30
            details['topic_introduced'] = True
        else:
            details['topic_introduced'] = False

        # 3. No dangling references (30 points)
        # Count pronouns in first sentence
        pronoun_count = sum(1 for word in words if word in UNRESOLVED_PRONOUNS)
        details['first_sentence_pronoun_count'] = pronoun_count

        # If first sentence has <=1 pronoun, likely self-sufficient
        if pronoun_count <= 1:
            score += 30
            details['no_dangling_references'] = True
        elif pronoun_count == 2:
            score += 15  # Partial credit
            details['no_dangling_references'] = False
        else:
            details['no_dangling_references'] = False

        return {'score': score, 'details': details}

    def calculate_length_appropriateness_score(self, text: str,
                                               optimal_min: int = 50,
                                               optimal_max: int = 600) -> Dict[str, Any]:
        """
        Calculate length appropriateness score (0-100).

        Uses a sigmoid-like scoring function:
        - Optimal range (50-600 words): 100 points
        - Too short (<50): Penalty based on how far below
        - Too long (>600): Penalty based on how far above

        Score function:
        - <10 words: 0 points
        - 10-50 words: Linear increase from 0 to 100
        - 50-600 words: 100 points (optimal)
        - 600-1000 words: Linear decrease from 100 to 50
        - >1000 words: Sharp penalty, min 20 points

        Args:
            text: Chunk text to evaluate
            optimal_min: Minimum optimal word count (default: 50)
            optimal_max: Maximum optimal word count (default: 600)

        Returns:
            Dict with score and detailed breakdown
        """
        if not text or not text.strip():
            return {'score': 0, 'details': {'error': 'Empty text'}}

        words = text.split()
        word_count = len(words)
        details = {'word_count': word_count}

        # Scoring logic
        if word_count < 10:
            score = 0
            details['category'] = 'critically_short'

        elif word_count < optimal_min:
            # Linear increase from 0 to 100
            score = int((word_count / optimal_min) * 100)
            details['category'] = 'short'

        elif word_count <= optimal_max:
            # Optimal range
            score = 100
            details['category'] = 'optimal'

        elif word_count <= 1000:
            # Linear decrease from 100 to 50
            excess = word_count - optimal_max
            max_excess = 1000 - optimal_max
            penalty = (excess / max_excess) * 50
            score = int(100 - penalty)
            details['category'] = 'long'

        else:
            # Very long - sharp penalty
            score = max(20, int(100 - (word_count - 1000) / 10))
            details['category'] = 'very_long'

        details['optimal_range'] = f"{optimal_min}-{optimal_max} words"

        return {'score': score, 'details': details}

    def evaluate_chunk(self, text: str) -> Dict[str, Any]:
        """
        Evaluate a chunk across all 5 metrics.

        Args:
            text: Chunk text to evaluate

        Returns:
            Dict with all scores and overall quality score
        """
        results = {
            'completeness': self.calculate_completeness_score(text),
            'coherence': self.calculate_coherence_score(text),
            'information_density': self.calculate_information_density_score(text),
            'self_sufficiency': self.calculate_self_sufficiency_score(text),
            'length_appropriateness': self.calculate_length_appropriateness_score(text)
        }

        # Calculate overall quality score (weighted average)
        weights = {
            'completeness': 0.20,
            'coherence': 0.25,
            'information_density': 0.25,
            'self_sufficiency': 0.15,
            'length_appropriateness': 0.15
        }

        overall_score = sum(
            results[metric]['score'] * weight
            for metric, weight in weights.items()
        )

        results['overall_quality_score'] = round(overall_score, 2)
        results['text_length'] = len(text)

        return results


# === DATABASE EVALUATION ===

class DatabaseChunkEvaluator:
    """Evaluates all chunks in the database."""

    def __init__(self):
        """Initialize the evaluator."""
        self.db_url = get_db_url_safe()
        self.metrics_calculator = ChunkQualityMetrics()

    def fetch_all_chunks(self, limit: Optional[int] = None, table: str = "chunks") -> List[Dict[str, Any]]:
        """
        Fetch chunks from database.

        Args:
            limit: Optional limit on number of chunks to fetch
            table: Table name to fetch from ("chunks" or "chunks_semantic")

        Returns:
            List of chunk dicts with text and metadata
        """
        if not PSYCOPG_AVAILABLE:
            raise RuntimeError("psycopg not available - cannot connect to database")

        query = f"""
            SELECT
                c.chunk_id,
                c.doc_id,
                c.text,
                d.title,
                d.source_name,
                LENGTH(c.text) as text_length
            FROM {table} c
            LEFT JOIN docs d ON c.doc_id = d.doc_id
            ORDER BY c.chunk_id
        """

        if limit:
            query += f" LIMIT {limit}"

        with psycopg.connect(self.db_url) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(query)
                chunks = cur.fetchall()

        return chunks

    def evaluate_all_chunks(self, limit: Optional[int] = None, table: str = "chunks") -> Dict[str, Any]:
        """
        Evaluate all chunks in the database.

        Args:
            limit: Optional limit on number of chunks to evaluate
            table: Table name to evaluate from ("chunks" or "chunks_semantic")

        Returns:
            Dict with evaluation results and statistics
        """
        logger.info(f"Fetching chunks from {table} table...")
        chunks = self.fetch_all_chunks(limit=limit, table=table)
        logger.info(f"Fetched {len(chunks)} chunks")

        if not chunks:
            return {'error': 'No chunks found in database'}

        logger.info("Evaluating chunks...")
        results = []

        for i, chunk in enumerate(chunks):
            if i % 100 == 0:
                logger.info(f"Progress: {i}/{len(chunks)} chunks evaluated")

            text = chunk['text'] or ''

            evaluation = self.metrics_calculator.evaluate_chunk(text)
            evaluation['chunk_id'] = chunk['chunk_id']
            evaluation['doc_id'] = chunk['doc_id']
            evaluation['title'] = chunk['title']

            results.append(evaluation)

        logger.info("Calculating statistics...")
        statistics = self._calculate_statistics(results)

        return {
            'total_chunks': len(chunks),
            'evaluations': results,
            'statistics': statistics
        }

    def _calculate_statistics(self, results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Calculate aggregate statistics from evaluation results."""

        # Extract scores
        overall_scores = [r['overall_quality_score'] for r in results]
        completeness_scores = [r['completeness']['score'] for r in results]
        coherence_scores = [r['coherence']['score'] for r in results]
        density_scores = [r['information_density']['score'] for r in results]
        sufficiency_scores = [r['self_sufficiency']['score'] for r in results]
        length_scores = [r['length_appropriateness']['score'] for r in results]

        def calc_stats(scores):
            return {
                'mean': round(np.mean(scores), 2),
                'median': round(np.median(scores), 2),
                'std': round(np.std(scores), 2),
                'min': round(min(scores), 2),
                'max': round(max(scores), 2)
            }

        return {
            'overall_quality': calc_stats(overall_scores),
            'completeness': calc_stats(completeness_scores),
            'coherence': calc_stats(coherence_scores),
            'information_density': calc_stats(density_scores),
            'self_sufficiency': calc_stats(sufficiency_scores),
            'length_appropriateness': calc_stats(length_scores)
        }


# === REPORTING ===

def print_evaluation_summary(evaluation_results: Dict[str, Any]):
    """Print a formatted summary of evaluation results."""

    print("=" * 80)
    print("CHUNK QUALITY EVALUATION REPORT")
    print("=" * 80)
    print()

    total = evaluation_results['total_chunks']
    stats = evaluation_results['statistics']

    print(f"Total Chunks Evaluated: {total:,}")
    print()

    print("=" * 80)
    print("AGGREGATE STATISTICS (0-100 scale)")
    print("=" * 80)
    print()

    metrics = [
        ('Overall Quality Score', stats['overall_quality']),
        ('Completeness Score', stats['completeness']),
        ('Coherence Score', stats['coherence']),
        ('Information Density Score', stats['information_density']),
        ('Self-Sufficiency Score', stats['self_sufficiency']),
        ('Length Appropriateness Score', stats['length_appropriateness'])
    ]

    for name, metric_stats in metrics:
        print(f"{name}:")
        print(f"  Mean:   {metric_stats['mean']:.2f}")
        print(f"  Median: {metric_stats['median']:.2f}")
        print(f"  Std:    {metric_stats['std']:.2f}")
        print(f"  Range:  {metric_stats['min']:.2f} - {metric_stats['max']:.2f}")
        print()

    print("=" * 80)
    print("SAMPLE EVALUATIONS")
    print("=" * 80)
    print()

    evaluations = evaluation_results['evaluations']

    # Show best chunk
    best_chunk = max(evaluations, key=lambda x: x['overall_quality_score'])
    print(f"[BEST] BEST CHUNK (Score: {best_chunk['overall_quality_score']:.2f}):")
    print(f"   Chunk ID: {best_chunk['chunk_id']}")
    print(f"   Document: {best_chunk['title']}")
    print(f"   Completeness: {best_chunk['completeness']['score']}")
    print(f"   Coherence: {best_chunk['coherence']['score']}")
    print(f"   Info Density: {best_chunk['information_density']['score']}")
    print(f"   Self-Sufficiency: {best_chunk['self_sufficiency']['score']}")
    print(f"   Length Score: {best_chunk['length_appropriateness']['score']}")
    print()

    # Show worst chunk
    worst_chunk = min(evaluations, key=lambda x: x['overall_quality_score'])
    print(f"[WORST] WORST CHUNK (Score: {worst_chunk['overall_quality_score']:.2f}):")
    print(f"   Chunk ID: {worst_chunk['chunk_id']}")
    print(f"   Document: {worst_chunk['title']}")
    print(f"   Completeness: {worst_chunk['completeness']['score']}")
    print(f"   Coherence: {worst_chunk['coherence']['score']}")
    print(f"   Info Density: {worst_chunk['information_density']['score']}")
    print(f"   Self-Sufficiency: {worst_chunk['self_sufficiency']['score']}")
    print(f"   Length Score: {worst_chunk['length_appropriateness']['score']}")
    print()

    print("=" * 80)


# === MAIN ===

def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Evaluate chunk quality in database")
    parser.add_argument('--limit', type=int, help='Limit number of chunks to evaluate')
    parser.add_argument('--export', type=str, help='Export results to JSON file')
    args = parser.parse_args()

    try:
        evaluator = DatabaseChunkEvaluator()
        results = evaluator.evaluate_all_chunks(limit=args.limit)

        print_evaluation_summary(results)

        if args.export:
            logger.info(f"Exporting results to {args.export}...")
            with open(args.export, 'w') as f:
                json.dump(results, f, indent=2)
            logger.info("Export complete")

        return 0

    except Exception as e:
        logger.error(f"Error during evaluation: {e}", exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
