"""
Text embedding generation using sentence-transformers.

This module provides:
- MiniLM 384-dimensional embeddings optimized for semantic similarity
- Normalized vectors for efficient cosine similarity in PostgreSQL with pgvector
- Batch processing for efficiency  
- Database-ready vector format
- Caching and error handling
"""

import logging
from typing import List, Union
import numpy as np

try:
    from sentence_transformers import SentenceTransformer
    SENTENCE_TRANSFORMERS_AVAILABLE = True
except ImportError:
    SENTENCE_TRANSFORMERS_AVAILABLE = False
    logging.warning("sentence-transformers not available. Install with: pip install sentence-transformers")

_model = None
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIM = 384


def _get_model():
    """
    Get or initialize the sentence transformer model.
    
    Returns:
        SentenceTransformer model instance
        
    Raises:
        ImportError: If sentence-transformers is not available
        RuntimeError: If model fails to load
    """
    global _model
    
    if not SENTENCE_TRANSFORMERS_AVAILABLE:
        raise ImportError(
            "sentence-transformers is required. Install with: pip install sentence-transformers"
        )
    
    if _model is None:
        try:
            logging.info(f"Loading embedding model: {MODEL_NAME}")
            _model = SentenceTransformer(MODEL_NAME)
            logging.info(f"Model loaded successfully. Embedding dimension: {EMBEDDING_DIM}")
        except Exception as e:
            logging.error(f"Failed to load embedding model: {e}")
            raise RuntimeError(f"Failed to load embedding model: {e}")
    
    return _model


def embed_texts(texts: Union[str, List[str]], normalize: bool = True) -> List[List[float]]:
    """
    Generate embeddings for input texts using MiniLM model.
    
    Optimized for database storage and semantic similarity search.
    
    Args:
        texts: Single text string or list of text strings
        normalize: Whether to normalize embeddings for cosine similarity (default: True)
        
    Returns:
        List of 384-dimensional embedding vectors as lists of floats,
        ready for database storage with pgvector
        
    Raises:
        ValueError: If texts is empty or invalid
        RuntimeError: If embedding generation fails
    """
    if not texts:
        raise ValueError("texts cannot be empty")
    
    if isinstance(texts, str):
        texts = [texts]
    
    if not all(isinstance(text, str) and text.strip() for text in texts):
        raise ValueError("All texts must be non-empty strings")
    
    try:
        model = _get_model()
        
        logging.debug(f"Generating embeddings for {len(texts)} texts")
        embeddings = model.encode(
            texts, 
            normalize_embeddings=normalize,
            show_progress_bar=len(texts) > 10, 
            convert_to_numpy=True,
            device=None 
        )
        
        embeddings_list = embeddings.tolist()
        
        for i, emb in enumerate(embeddings_list):
            if len(emb) != EMBEDDING_DIM:
                logging.warning(f"Embedding {i} has unexpected dimension: {len(emb)} vs {EMBEDDING_DIM}")
        
        logging.debug(f"Generated {len(embeddings_list)} embeddings of dimension {len(embeddings_list[0])}")
        return embeddings_list
        
    except Exception as e:
        logging.error(f"Failed to generate embeddings: {e}")
        raise RuntimeError(f"Failed to generate embeddings: {e}")


def embed_single_text(text: str, normalize: bool = True) -> List[float]:
    """
    Generate embedding for a single text string.
    
    Args:
        text: Input text string
        normalize: Whether to normalize embedding
        
    Returns:
        384-dimensional embedding vector as list of floats,
        ready for database storage
        
    Raises:
        ValueError: If text is empty or invalid
        RuntimeError: If embedding generation fails
    """
    if not text or not text.strip():
        raise ValueError("text cannot be empty")
    
    embeddings = embed_texts([text], normalize=normalize)
    return embeddings[0]


def embed_chunks_for_database(chunks: List[str], batch_size: int = 32) -> List[List[float]]:
    """
    Generate embeddings specifically optimized for database storage and retrieval.
    
    This function is designed to work with the chunking module and database storage.
    
    Args:
        chunks: List of text chunks from chunking.chunk_text()
        batch_size: Size of each processing batch for memory efficiency
        
    Returns:
        List of embedding vectors ready for PostgreSQL pgvector storage
    """
    if not chunks:
        logging.warning("No chunks provided for embedding generation")
        return []
    
    logging.info(f"Generating embeddings for {len(chunks)} chunks using batch size {batch_size}")
    
    all_embeddings = []
    total_batches = (len(chunks) + batch_size - 1) // batch_size
    
    for i in range(0, len(chunks), batch_size):
        batch_chunks = chunks[i:i + batch_size]
        batch_num = i // batch_size + 1
        
        logging.debug(f"Processing batch {batch_num}/{total_batches} ({len(batch_chunks)} chunks)")
        
        try:
            batch_embeddings = embed_texts(batch_chunks, normalize=True)
            all_embeddings.extend(batch_embeddings)
            
            if len(chunks) > 100:
                progress = (len(all_embeddings) / len(chunks)) * 100
                logging.info(f"Embedding progress: {len(all_embeddings)}/{len(chunks)} ({progress:.1f}%)")
                
        except Exception as e:
            logging.error(f"Failed to process batch {batch_num}: {e}")
            zero_vector = [0.0] * EMBEDDING_DIM
            all_embeddings.extend([zero_vector] * len(batch_chunks))
    
    logging.info(f"Successfully generated {len(all_embeddings)} embeddings")
    return all_embeddings


def cosine_similarity(vec1: List[float], vec2: List[float]) -> float:
    """
    Calculate cosine similarity between two embedding vectors.
    
    Note: If using pgvector in PostgreSQL, you can also use:
    SELECT embedding <=> other_embedding FROM chunks; -- cosine distance (lower = more similar)
    SELECT 1 - (embedding <=> other_embedding) FROM chunks; -- cosine similarity
    
    Args:
        vec1: First embedding vector
        vec2: Second embedding vector
        
    Returns:
        Cosine similarity score (-1 to 1, higher = more similar)
        
    Raises:
        ValueError: If vectors have different dimensions
    """
    if len(vec1) != len(vec2):
        raise ValueError(f"Vector dimensions must match: {len(vec1)} vs {len(vec2)}")
    
    v1 = np.array(vec1)
    v2 = np.array(vec2)
    
    dot_product = np.dot(v1, v2)
    norm_v1 = np.linalg.norm(v1)
    norm_v2 = np.linalg.norm(v2)
    
    if norm_v1 == 0 or norm_v2 == 0:
        return 0.0
    
    return float(dot_product / (norm_v1 * norm_v2))

def verify_embeddings_quality(embeddings: List[List[float]]) -> dict:
    """
    Verify the quality and consistency of generated embeddings.
    
    Args:
        embeddings: List of embedding vectors
        
    Returns:
        Dictionary with quality metrics
    """
    if not embeddings:
        return {"error": "No embeddings provided"}
    
    dimensions = [len(emb) for emb in embeddings]
    expected_dim = EMBEDDING_DIM
    
    zero_vectors = sum(1 for emb in embeddings if all(x == 0 for x in emb))
    
    all_values = [val for emb in embeddings for val in emb]
    mean_val = np.mean(all_values) if all_values else 0
    std_val = np.std(all_values) if all_values else 0
    
    return {
        "total_embeddings": len(embeddings),
        "expected_dimension": expected_dim,
        "actual_dimensions": {
            "min": min(dimensions),
            "max": max(dimensions),
            "consistent": all(d == expected_dim for d in dimensions)
        },
        "zero_vectors": zero_vectors,
        "statistics": {
            "mean_value": float(mean_val),
            "std_value": float(std_val),
            "value_range": {
                "min": float(min(all_values)) if all_values else 0,
                "max": float(max(all_values)) if all_values else 0
            }
        },
        "ready_for_database": all(d == expected_dim for d in dimensions) and zero_vectors == 0
    }


def get_model_info() -> dict:
    """
    Get information about the loaded embedding model.
    
    Returns:
        Dictionary with model information including database compatibility
    """
    try:
        model = _get_model()
        return {
            'model_name': MODEL_NAME,
            'embedding_dimension': EMBEDDING_DIM,
            'max_seq_length': getattr(model, 'max_seq_length', 'unknown'),
            'device': str(model.device) if hasattr(model, 'device') else 'unknown',
            'normalized_embeddings': True,
            'database_compatible': True,
            'pgvector_ready': True,
            'similarity_metric': 'cosine',
            'recommended_index_type': 'ivfflat or hnsw'
        }
    except Exception as e:
        return {
            'model_name': MODEL_NAME,
            'embedding_dimension': EMBEDDING_DIM,
            'error': str(e),
            'database_compatible': False
        }


def create_pgvector_index_sql(table_name: str = 'chunks', column_name: str = 'embedding') -> str:
    """
    Generate SQL for creating optimal pgvector index for similarity search.
    
    Args:
        table_name: Name of the table containing embeddings
        column_name: Name of the embedding column
        
    Returns:
        SQL statement for creating the index
    """
    return f"""
-- Create optimal index for cosine similarity search on {EMBEDDING_DIM}d vectors
CREATE INDEX IF NOT EXISTS {table_name}_{column_name}_cosine_idx 
ON {table_name} 
USING ivfflat ({column_name} vector_cosine_ops) 
WITH (lists = 100);

-- Alternative HNSW index for better performance (PostgreSQL 14+ with pgvector 0.3.0+)
-- CREATE INDEX IF NOT EXISTS {table_name}_{column_name}_hnsw_idx 
-- ON {table_name} 
-- USING hnsw ({column_name} vector_cosine_ops) 
-- WITH (m = 16, ef_construction = 64);
"""


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Test embeddings for database storage")
    parser.add_argument("--text", default="This is a test sentence for semantic similarity.", 
                       help="Text to embed")
    parser.add_argument("--batch-test", action="store_true", 
                       help="Test batch processing with sample chunks")
    
    args = parser.parse_args()
    
    logging.basicConfig(level=logging.INFO)
    
    print("=== Embedding Model Information ===")
    info = get_model_info()
    for key, value in info.items():
        print(f"{key}: {value}")
    
    print("\n=== Single Text Embedding Test ===")
    print(f"Input text: {args.text}")
    try:
        embedding = embed_single_text(args.text)
        print(f"Embedding dimension: {len(embedding)}")
        print(f"First 5 values: {embedding[:5]}")
        print(f"Database ready: {len(embedding) == EMBEDDING_DIM}")
    except Exception as e:
        print(f"Error: {e}")
    
    if args.batch_test:
        print("\n=== Batch Processing Test ===")
        sample_chunks = [
            "This is the first chunk of text that represents a portion of a larger document. It contains medical information about patient care protocols.",
            "The second chunk discusses treatment methodologies and clinical guidelines that healthcare providers should follow when treating patients.",
            "This third chunk covers diagnostic procedures and the importance of accurate patient assessment in clinical decision-making processes.",
            "The fourth chunk explains medication administration protocols and safety measures that must be implemented in hospital settings.",
            "Finally, this chunk addresses patient monitoring requirements and documentation standards for maintaining comprehensive medical records."
        ]
        
        try:
            embeddings = embed_chunks_for_database(sample_chunks, batch_size=2)
            print(f"Generated {len(embeddings)} embeddings for database storage")
            
            quality = verify_embeddings_quality(embeddings)
            print("Quality verification:")
            for key, value in quality.items():
                print(f"  {key}: {value}")
            
            if len(embeddings) >= 2:
                similarity = cosine_similarity(embeddings[0], embeddings[1])
                print(f"Similarity between first two chunks: {similarity:.4f}")
            
            print("\n=== Database Index SQL ===")
            print(create_pgvector_index_sql())
            
        except Exception as e:
            print(f"Batch processing error: {e}")