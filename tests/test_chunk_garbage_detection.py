#!/usr/bin/env python3
"""
Database chunk quality analysis test - PDF Garbage/Artifact Detection

Analyzes chunks in the database to detect:
1. PDF garbage/artifacts (endstream, obj, binary encodings)
2. Total chunk count
3. Quality statistics

TABLE SELECTION:
Configure which table to analyze by changing TABLE_NAME in test_chunk_quality_analysis():
  - "chunks"          : Original character-based chunking (700-900 chars)
  - "chunks_semantic" : LlamaIndex semantic chunking (512 tokens ≈ 2000 chars)

Usage:
    make test-chunk-garbage
    OR
    docker compose exec api pytest tests/test_chunk_garbage_detection.py -v -s
"""

import os
import sys
import re
from pathlib import Path
from typing import List, Dict, Any, Tuple
import pytest

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# Handle imports with fallbacks
try:
    import psycopg
    from psycopg.rows import dict_row
    PSYCOPG_AVAILABLE = True
except ImportError:
    PSYCOPG_AVAILABLE = False

try:
    from src.solara_ds.db_guard import get_db_url
    DB_GUARD_AVAILABLE = True
except ImportError:
    DB_GUARD_AVAILABLE = False


def get_db_url_fallback():
    """Fallback DB URL getter if db_guard is not available."""
    if DB_GUARD_AVAILABLE:
        from src.solara_ds.db_guard import get_db_url
        return get_db_url()

    # Fallback to environment variables
    db_url = os.getenv("DATABASE_URL")
    if db_url:
        return db_url

    # Local fallback - use correct credentials from .env
    return "postgresql://raguser:ragpass@localhost:5432/rag"


class ChunkQualityAnalyzer:
    """Analyzes chunk quality in the database."""

    def __init__(self):
        self.db_url = get_db_url_fallback()

        # PDF artifact patterns
        self.pdf_patterns = [
            re.compile(r'endstream\s+endobj', re.IGNORECASE),
            re.compile(r'\d+\s+0\s+obj\s*<<', re.IGNORECASE),
            re.compile(r'/BaseFont\s+/[A-Z]+', re.IGNORECASE),
            re.compile(r'/Type\s+/Font', re.IGNORECASE),
            re.compile(r'/Subtype\s+/(TrueType|Type1)', re.IGNORECASE),
            re.compile(r'>>stream\s+H[Ԓ-Ԕ]', re.IGNORECASE),
            re.compile(r'/ExtGState<<>>', re.IGNORECASE),
            re.compile(r'/FontDescriptor\s+\d+\s+0\s+R', re.IGNORECASE),
        ]

        # Binary/encoding patterns (high density of non-ASCII chars)
        self.encoding_patterns = [
            re.compile(r'[Ԑ-ԯ]{3,}'),  # Unicode private use area
            re.compile(r'[À-ÿ]{10,}'),  # High density Latin extended
            re.compile(r'[Α-ω]{5,}'),   # Greek chars (often in encodings)
            re.compile(r'[А-я]{5,}'),   # Cyrillic chars
        ]

    def is_pdf_garbage(self, text: str) -> Tuple[bool, List[str]]:
        """Check if text contains PDF artifacts."""
        if not text:
            return False, []

        reasons = []

        # Check PDF patterns
        for pattern in self.pdf_patterns:
            if pattern.search(text):
                reasons.append(f"PDF artifact: {pattern.pattern}")

        # Check encoding patterns
        for pattern in self.encoding_patterns:
            if pattern.search(text):
                reasons.append(f"Binary encoding: {pattern.pattern}")

        # Check for high density of non-printable characters
        non_printable = sum(1 for c in text if ord(c) > 127 or (ord(c) < 32 and c not in '\n\r\t'))
        if len(text) > 100 and non_printable / len(text) > 0.3:
            reasons.append(f"High non-printable ratio: {non_printable}/{len(text)} ({non_printable/len(text):.2%})")

        # Check for very short chunks with weird characters
        if len(text.strip()) < 50 and any(ord(c) > 1000 for c in text):
            reasons.append("Short chunk with Unicode artifacts")

        return len(reasons) > 0, reasons

    def analyze_chunks(self, table: str = "chunks_semantic") -> Dict[str, Any]:
        """
        Analyze all chunks in the database.

        Args:
            table: Table name to analyze ("chunks" or "chunks_semantic")
        """
        with psycopg.connect(self.db_url) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                # Get total count from the specified table
                cur.execute(f"SELECT COUNT(*) as total_chunks FROM {table}")
                total_chunks = cur.fetchone()['total_chunks']

                # Get all chunks for analysis
                cur.execute(f"""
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
                """)

                chunks = cur.fetchall()

        # Analyze each chunk
        garbage_chunks = []
        clean_chunks = 0
        length_stats = []

        for chunk in chunks:
            text = chunk['text'] or ''
            length_stats.append(len(text))

            is_garbage, reasons = self.is_pdf_garbage(text)

            if is_garbage:
                garbage_chunks.append({
                    'chunk_id': chunk['chunk_id'],
                    'doc_id': chunk['doc_id'],
                    'title': chunk['title'],
                    'source_name': chunk['source_name'],
                    'text_length': chunk['text_length'],
                    'reasons': reasons,
                    'preview': text[:200] + '...' if len(text) > 200 else text
                })
            else:
                clean_chunks += 1

        # Analyze clean chunks for chunking quality
        clean_chunk_analysis = self.analyze_clean_chunks(chunks)

        return {
            'total_chunks': total_chunks,
            'clean_chunks': clean_chunks,
            'garbage_chunks': len(garbage_chunks),
            'garbage_percentage': (len(garbage_chunks) / total_chunks * 100) if total_chunks > 0 else 0,
            'garbage_details': garbage_chunks,
            'clean_chunk_analysis': clean_chunk_analysis,
            'length_stats': {
                'min': min(length_stats) if length_stats else 0,
                'max': max(length_stats) if length_stats else 0,
                'avg': sum(length_stats) / len(length_stats) if length_stats else 0,
            }
        }

    def analyze_clean_chunks(self, chunks) -> Dict[str, Any]:
        """Analyze the quality of clean chunks for chunking logic evaluation."""
        clean_chunks = []

        for chunk in chunks:
            text = chunk['text'] or ''
            is_garbage, _ = self.is_pdf_garbage(text)

            if not is_garbage and len(text.strip()) > 50:  # Focus on substantial clean chunks
                clean_chunks.append({
                    'chunk_id': chunk['chunk_id'],
                    'doc_id': chunk['doc_id'],
                    'title': chunk['title'],
                    'text': text,
                    'length': len(text),
                })

        if not clean_chunks:
            return {'clean_samples': [], 'chunking_analysis': {}}

        # Analyze chunking quality
        lengths = [c['length'] for c in clean_chunks]
        target_range_700_900 = sum(1 for l in lengths if 700 <= l <= 900)

        # Sample different length categories
        samples = {
            'short': [c for c in clean_chunks if c['length'] < 500][:2],
            'target': [c for c in clean_chunks if 700 <= c['length'] <= 900][:3],
            'long': [c for c in clean_chunks if c['length'] > 1500][:2],
        }

        # Check for chunking artifacts
        chunking_issues = []
        for chunk in clean_chunks[:20]:  # Check first 20 clean chunks
            text = chunk['text']

            # Check for abrupt cuts
            if not text.strip().endswith(('.', '!', '?', ':', ';')):
                chunking_issues.append(f"Abrupt cut: '{text[-50:]}'")

            # Check for incomplete sentences at start
            first_word = text.strip().split()[0] if text.strip().split() else ""
            if first_word and first_word[0].islower() and not first_word.startswith(('and', 'or', 'but', 'the', 'a', 'an')):
                chunking_issues.append(f"Incomplete start: '{text[:50]}...'")

        return {
            'clean_samples': samples,
            'chunking_analysis': {
                'total_clean': len(clean_chunks),
                'length_stats': {
                    'min': min(lengths),
                    'max': max(lengths),
                    'avg': sum(lengths) / len(lengths),
                    'in_target_range': target_range_700_900,
                    'target_percentage': (target_range_700_900 / len(clean_chunks)) * 100
                },
                'chunking_issues': chunking_issues[:10]  # Limit to 10 issues
            }
        }

    def print_summary(self, analysis: Dict[str, Any]):
        """Print analysis summary."""
        print("=" * 60)
        print("CHUNK QUALITY ANALYSIS REPORT")
        print("=" * 60)
        print()

        print(f"[*] OVERALL STATISTICS:")
        print(f"  Total chunks in database: {analysis['total_chunks']:,}")
        print(f"  Clean chunks: {analysis['clean_chunks']:,}")
        print(f"  Garbage chunks: {analysis['garbage_chunks']:,}")
        print(f"  Garbage percentage: {analysis['garbage_percentage']:.2f}%")
        print()

        print(f"[*] CHUNK LENGTH STATISTICS:")
        stats = analysis['length_stats']
        print(f"  Min length: {stats['min']:,} chars")
        print(f"  Max length: {stats['max']:,} chars")
        print(f"  Avg length: {stats['avg']:.1f} chars")
        print()

        # Clean chunk analysis
        if 'clean_chunk_analysis' in analysis:
            clean_analysis = analysis['clean_chunk_analysis']
            chunking_stats = clean_analysis['chunking_analysis']

            print(f"[*] CLEAN CHUNK ANALYSIS:")
            print(f"  Analyzed clean chunks: {chunking_stats['total_clean']:,}")
            cstats = chunking_stats['length_stats']
            print(f"  Clean chunk lengths: {cstats['min']}-{cstats['max']} chars (avg: {cstats['avg']:.0f})")
            print(f"  In target range (700-900): {cstats['in_target_range']:,} ({cstats['target_percentage']:.1f}%)")
            print()

            if chunking_stats['chunking_issues']:
                print(f"[!] CHUNKING QUALITY ISSUES:")
                for issue in chunking_stats['chunking_issues'][:5]:
                    print(f"    - {issue}")
                if len(chunking_stats['chunking_issues']) > 5:
                    print(f"    ... and {len(chunking_stats['chunking_issues']) - 5} more issues")
                print()

            # Show samples
            samples = clean_analysis['clean_samples']
            if samples['target']:
                print(f"[OK] GOOD CHUNKING SAMPLES (target range 700-900 chars):")
                print("-" * 60)
                for i, chunk in enumerate(samples['target'][:2]):
                    print(f"  [{i+1}] Length: {chunk['length']} chars")
                    print(f"      Doc: {chunk['title']}")
                    preview = chunk['text'][:200] + "..." if len(chunk['text']) > 200 else chunk['text']
                    print(f"      Text: {repr(preview)}")
                    print()

            if samples['short']:
                print(f"[!] SHORT CHUNKS (<500 chars):")
                print("-" * 40)
                for i, chunk in enumerate(samples['short'][:2]):
                    print(f"  [{i+1}] Length: {chunk['length']} chars")
                    print(f"      Text: {repr(chunk['text'][:150])}")
                    print()

            if samples['long']:
                print(f"[!] LONG CHUNKS (>1500 chars):")
                print("-" * 40)
                for i, chunk in enumerate(samples['long'][:1]):
                    print(f"  [{i+1}] Length: {chunk['length']} chars")
                    print(f"      Text: {repr(chunk['text'][:200])}")
                    print()

        if analysis['garbage_chunks'] > 0:
            print(f"[X] GARBAGE CHUNK SAMPLES (showing first 5):")
            print("-" * 60)

            for i, chunk in enumerate(analysis['garbage_details'][:5]):
                print(f"  [{i+1}] Chunk ID: {chunk['chunk_id']}")
                print(f"      Doc: {chunk['title']} ({chunk['source_name']})")
                print(f"      Length: {chunk['text_length']} chars")
                print(f"      Issues: {', '.join(chunk['reasons'])}")
                print(f"      Preview: {repr(chunk['preview'][:100])}")
                print()

            if len(analysis['garbage_details']) > 5:
                print(f"      ... and {len(analysis['garbage_details']) - 5} more garbage chunks")
                print()

        print("=" * 60)


def test_chunk_quality_analysis():
    """
    Test chunk quality analysis - runnable with pytest.

    Analyzes chunks_semantic table by default.
    Change TABLE_NAME below to analyze different chunking strategies.
    """
    # Skip test if dependencies not available
    if not PSYCOPG_AVAILABLE:
        pytest.skip("psycopg not available - run inside Docker container")

    # ============================================================================
    # TABLE SELECTION: Choose which chunking strategy to evaluate
    # ============================================================================
    # Options:
    #   - "chunks"          : Original character-based chunking (700-900 chars)
    #   - "chunks_semantic" : LlamaIndex semantic chunking (512 tokens ≈ 2000 chars)
    # ============================================================================
    TABLE_NAME = "chunks_semantic"  # <-- CHANGE THIS to switch between chunk tables
    # ============================================================================

    print(f"Starting chunk quality analysis for table: {TABLE_NAME}...")

    analyzer = ChunkQualityAnalyzer()
    analysis = analyzer.analyze_chunks(table=TABLE_NAME)
    analyzer.print_summary(analysis)

    # Store results for assertions
    total_chunks = analysis['total_chunks']
    garbage_percentage = analysis['garbage_percentage']

    # Basic sanity checks
    assert total_chunks > 0, "Database should contain chunks"
    assert analysis['clean_chunks'] >= 0, "Clean chunk count should be non-negative"
    assert analysis['garbage_chunks'] >= 0, "Garbage chunk count should be non-negative"
    assert analysis['clean_chunks'] + analysis['garbage_chunks'] == total_chunks, "Counts should add up"

    # Report results
    if garbage_percentage > 10:
        print(f"[!] WARNING: High garbage percentage ({garbage_percentage:.2f}%)")
    elif garbage_percentage > 0:
        print(f"[i] INFO: Some garbage chunks found ({garbage_percentage:.2f}%)")
    else:
        print("[OK] All chunks appear to be clean text")

    # Don't fail the test for data quality issues - just report them
    # Store analysis in a global for potential access (pytest best practice)
    globals()['last_analysis'] = analysis


def main():
    """Run chunk quality analysis standalone."""
    try:
        result = test_chunk_quality_analysis()
        return 0 if result['garbage_percentage'] <= 10 else 1
    except Exception as e:
        print(f"❌ Error during analysis: {e}")
        return 1


if __name__ == "__main__":
    exit(main())