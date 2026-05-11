"""
Semantic Chunking using LlamaIndex SentenceSplitter.

This module provides semantic-aware chunking that:
- Respects sentence boundaries
- Uses semantic similarity to group related sentences
- Provides more intelligent splits than character-based chunking

Comparison with chunking.py (original):
- Original: Character-based (700-900 chars), sentence boundary aware
- This: Semantic-based, groups related sentences together

Usage:
    from src.solara_ds.chunking_semantic import chunk_text_semantic

    chunks = chunk_text_semantic(text, chunk_size=512, chunk_overlap=50)

Dependencies:
    pip install llama-index-core
"""

from __future__ import annotations
import logging
from typing import List, Optional

logger = logging.getLogger(__name__)

# Try to import LlamaIndex
try:
    from llama_index.core.node_parser import SentenceSplitter
    LLAMA_INDEX_AVAILABLE = True
except ImportError:
    LLAMA_INDEX_AVAILABLE = False
    logger.warning(
        "llama-index-core not available. Install with: pip install llama-index-core"
    )

# Fallback to original chunking if LlamaIndex not available
try:
    from .chunking import chunk_text as chunk_text_fallback
    FALLBACK_AVAILABLE = True
except ImportError:
    FALLBACK_AVAILABLE = False


def chunk_text_semantic(
    text: str,
    chunk_size: int = 512,
    chunk_overlap: int = 50,
    separator: str = " ",
) -> List[str]:
    """
    Split text into semantic chunks using LlamaIndex SentenceSplitter.

    This uses a more intelligent approach than character counting:
    - Respects sentence boundaries
    - Can use semantic similarity to group related content
    - Better preserves context

    Args:
        text: Input text to chunk
        chunk_size: Target chunk size in tokens (not characters!)
                   Default: 512 tokens (~400 words, ~2000 chars)
        chunk_overlap: Number of overlapping tokens between chunks
                      Default: 50 tokens (~40 words, ~200 chars)
        separator: Token separator (default: space)

    Returns:
        List of text chunks

    Notes:
        - chunk_size is in TOKENS, not characters
        - 1 token ≈ 0.75 words ≈ 4 characters (rough estimate)
        - 512 tokens ≈ 384 words ≈ 2048 characters
        - Falls back to original chunking if LlamaIndex unavailable

    Examples:
        # Default (512 tokens ≈ ~2000 chars)
        chunks = chunk_text_semantic(text)

        # Smaller chunks (256 tokens ≈ ~1000 chars)
        chunks = chunk_text_semantic(text, chunk_size=256, chunk_overlap=25)

        # Larger chunks (1024 tokens ≈ ~4000 chars)
        chunks = chunk_text_semantic(text, chunk_size=1024, chunk_overlap=100)
    """
    if not text or not text.strip():
        return []

    # Fallback to original chunking if LlamaIndex not available
    if not LLAMA_INDEX_AVAILABLE:
        logger.warning(
            "LlamaIndex not available, falling back to character-based chunking"
        )
        if FALLBACK_AVAILABLE:
            # Convert token sizes to character estimates
            # 1 token ≈ 4 characters
            char_size = chunk_size * 4
            char_overlap = chunk_overlap * 4

            # Use original chunker with estimated character sizes
            # Original uses min_chars, max_chars - we'll use chunk_size as target
            return chunk_text_fallback(
                text,
                min_chars=int(char_size * 0.8),  # 80% of target
                max_chars=int(char_size * 1.2),  # 120% of target
                overlap=char_overlap
            )
        else:
            raise ImportError(
                "Neither LlamaIndex nor fallback chunker available. "
                "Install with: pip install llama-index-core"
            )

    try:
        from llama_index.core import Document

        # Create sentence splitter
        splitter = SentenceSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separator=separator,
        )

        # Create LlamaIndex Document object
        document = Document(text=text)

        # Split text into chunks
        # LlamaIndex returns TextNode objects, we need to extract text
        nodes = splitter.get_nodes_from_documents([document])

        # Extract text from nodes
        chunks = [node.text for node in nodes if node.text.strip()]

        logger.debug(
            f"Semantic chunking: {len(text)} chars → {len(chunks)} chunks "
            f"(avg {len(text)//len(chunks) if chunks else 0} chars/chunk)"
        )

        return chunks

    except Exception as e:
        logger.error(f"Semantic chunking failed: {e}")

        # Try fallback
        if FALLBACK_AVAILABLE:
            logger.warning("Falling back to character-based chunking")
            char_size = chunk_size * 4
            char_overlap = chunk_overlap * 4
            return chunk_text_fallback(
                text,
                min_chars=int(char_size * 0.8),
                max_chars=int(char_size * 1.2),
                overlap=char_overlap
            )
        else:
            raise


def chunk_text_semantic_preset_small(text: str) -> List[str]:
    """
    Small semantic chunks (~1000 chars, good for precise retrieval).

    Settings: 256 tokens, 25 overlap
    Approximate: 200 words, 1000 characters

    Use when:
    - Need very focused chunks
    - High precision retrieval
    - Short answer queries
    """
    return chunk_text_semantic(text, chunk_size=256, chunk_overlap=25)


def chunk_text_semantic_preset_medium(text: str) -> List[str]:
    """
    Medium semantic chunks (~2000 chars, balanced).

    Settings: 512 tokens, 50 overlap
    Approximate: 400 words, 2000 characters

    Use when:
    - Balanced precision/context
    - General purpose retrieval
    - Most common use case
    """
    return chunk_text_semantic(text, chunk_size=512, chunk_overlap=50)


def chunk_text_semantic_preset_large(text: str) -> List[str]:
    """
    Large semantic chunks (~4000 chars, more context).

    Settings: 1024 tokens, 100 overlap
    Approximate: 800 words, 4000 characters

    Use when:
    - Need maximum context
    - Complex reasoning tasks
    - Longer document sections

    Warning: May exceed some embedding model limits (MiniLM ~256 tokens)
    """
    return chunk_text_semantic(text, chunk_size=1024, chunk_overlap=100)


def get_chunking_info() -> dict:
    """
    Get information about semantic chunking capabilities.

    Returns:
        Dict with chunking info and availability
    """
    return {
        "chunking_type": "semantic",
        "library": "llama-index-core",
        "available": LLAMA_INDEX_AVAILABLE,
        "fallback_available": FALLBACK_AVAILABLE,
        "chunk_unit": "tokens",
        "default_chunk_size": 512,
        "default_overlap": 50,
        "approximate_char_per_token": 4,
        "presets": {
            "small": {"tokens": 256, "chars": "~1000", "words": "~200"},
            "medium": {"tokens": 512, "chars": "~2000", "words": "~400"},
            "large": {"tokens": 1024, "chars": "~4000", "words": "~800"}
        },
        "advantages": [
            "Respects semantic boundaries",
            "Intelligent sentence grouping",
            "Better context preservation",
            "More natural splits"
        ],
        "disadvantages": [
            "Slower than character-based",
            "Token-based (not character-based)",
            "Variable chunk sizes",
            "Requires llama-index-core"
        ]
    }


if __name__ == "__main__":
    """Test semantic chunking."""
    import sys

    # Sample medical text for testing
    sample_text = """
    Diabetes mellitus is a chronic metabolic disorder characterized by elevated blood glucose levels.
    Type 1 diabetes results from autoimmune destruction of pancreatic beta cells, leading to absolute insulin deficiency.
    Type 2 diabetes is caused by insulin resistance and relative insulin deficiency.

    Treatment approaches vary based on diabetes type and severity.
    Type 1 diabetes requires lifelong insulin therapy via injection or insulin pump.
    Type 2 diabetes management begins with lifestyle modifications including diet and exercise.
    Oral medications such as metformin are commonly prescribed as first-line pharmacotherapy.

    Regular monitoring of blood glucose levels is essential for all diabetes patients.
    Target HbA1c levels should typically be below 7% for most adults.
    Complications of poorly controlled diabetes include cardiovascular disease, neuropathy, nephropathy, and retinopathy.

    Patient education plays a crucial role in diabetes management.
    Self-management skills include blood glucose monitoring, medication adherence, and recognizing hypoglycemia symptoms.
    Multidisciplinary care teams including endocrinologists, diabetes educators, and dietitians optimize patient outcomes.
    """

    print("=" * 80)
    print("SEMANTIC CHUNKING TEST")
    print("=" * 80)
    print()

    # Print info
    info = get_chunking_info()
    print(f"Library Available: {info['available']}")
    print(f"Fallback Available: {info['fallback_available']}")
    print()

    if not LLAMA_INDEX_AVAILABLE:
        print("⚠️  LlamaIndex not installed. Install with:")
        print("    pip install llama-index-core")
        print()
        if FALLBACK_AVAILABLE:
            print("✅ Will use fallback character-based chunking")
        else:
            print("❌ No chunking available")
            sys.exit(1)

    # Test different presets
    print("=" * 80)
    print("PRESET: SMALL (256 tokens ≈ 1000 chars)")
    print("=" * 80)
    chunks_small = chunk_text_semantic_preset_small(sample_text)
    for i, chunk in enumerate(chunks_small, 1):
        print(f"\nChunk {i} ({len(chunk)} chars, {len(chunk.split())} words):")
        print(f"  {chunk[:100]}...")

    print("\n" + "=" * 80)
    print("PRESET: MEDIUM (512 tokens ≈ 2000 chars)")
    print("=" * 80)
    chunks_medium = chunk_text_semantic_preset_medium(sample_text)
    for i, chunk in enumerate(chunks_medium, 1):
        print(f"\nChunk {i} ({len(chunk)} chars, {len(chunk.split())} words):")
        print(f"  {chunk[:100]}...")

    print("\n" + "=" * 80)
    print("PRESET: LARGE (1024 tokens ≈ 4000 chars)")
    print("=" * 80)
    chunks_large = chunk_text_semantic_preset_large(sample_text)
    for i, chunk in enumerate(chunks_large, 1):
        print(f"\nChunk {i} ({len(chunk)} chars, {len(chunk.split())} words):")
        print(f"  {chunk[:200]}...")

    print("\n" + "=" * 80)
    print("COMPARISON SUMMARY")
    print("=" * 80)
    print(f"Original text: {len(sample_text)} chars, {len(sample_text.split())} words")
    print(f"Small chunks:  {len(chunks_small)} chunks (avg {len(sample_text)//len(chunks_small)} chars)")
    print(f"Medium chunks: {len(chunks_medium)} chunks (avg {len(sample_text)//len(chunks_medium) if chunks_medium else 0} chars)")
    print(f"Large chunks:  {len(chunks_large)} chunks (avg {len(sample_text)//len(chunks_large) if chunks_large else 0} chars)")
    print()
