"""
Moderation caching to prevent duplicate AWS API calls
Caches moderation results for the same query within a request
"""

import hashlib
import logging
from typing import Dict, Optional
from functools import lru_cache
import threading

logger = logging.getLogger(__name__)

# Thread-local storage for request-scoped caching
_thread_local = threading.local()

# Global cache for cross-request caching (with TTL)
_global_cache = {}
_cache_lock = threading.Lock()


def get_request_cache() -> Dict[str, Dict]:
    """Get the thread-local cache for the current request."""
    if not hasattr(_thread_local, 'moderation_cache'):
        _thread_local.moderation_cache = {}
    return _thread_local.moderation_cache


def clear_request_cache():
    """Clear the thread-local cache for the current request."""
    if hasattr(_thread_local, 'moderation_cache'):
        _thread_local.moderation_cache.clear()


def get_cache_key(text: str, context: Optional[Dict] = None) -> str:
    """
    Generate a cache key for the given text and context.
    
    Args:
        text: The text to moderate
        context: Optional context
        
    Returns:
        str: Cache key
    """
    # Create a hash of the text and context
    cache_data = {
        'text': text.strip().lower(),
        'context': context or {}
    }
    
    # Convert to string and hash
    cache_str = str(sorted(cache_data.items()))
    return hashlib.md5(cache_str.encode()).hexdigest()


def get_cached_moderation(text: str, context: Optional[Dict] = None) -> Optional[Dict]:
    """
    Get cached moderation result for the given text.
    
    Args:
        text: The text to moderate
        context: Optional context
        
    Returns:
        Dict or None: Cached moderation result
    """
    cache_key = get_cache_key(text, context)
    
    # Check request-scoped cache first (fastest)
    request_cache = get_request_cache()
    if cache_key in request_cache:
        logger.debug(f"Cache hit (request-scoped): {cache_key[:8]}...")
        return request_cache[cache_key]
    
    # Check global cache (with lock)
    with _cache_lock:
        if cache_key in _global_cache:
            result = _global_cache[cache_key]
            logger.debug(f"Cache hit (global): {cache_key[:8]}...")
            return result
    
    return None


def cache_moderation_result(text: str, result: Dict, context: Optional[Dict] = None):
    """
    Cache a moderation result.
    
    Args:
        text: The text that was moderated
        result: The moderation result
        context: Optional context
    """
    cache_key = get_cache_key(text, context)
    
    # Cache in request-scoped cache (for immediate reuse)
    request_cache = get_request_cache()
    request_cache[cache_key] = result
    
    # Cache in global cache (for cross-request reuse)
    with _cache_lock:
        _global_cache[cache_key] = result
        
        # Limit global cache size (keep only last 1000 entries)
        if len(_global_cache) > 1000:
            # Remove oldest entries (simple FIFO)
            keys_to_remove = list(_global_cache.keys())[:100]
            for key in keys_to_remove:
                del _global_cache[key]
    
    logger.debug(f"Cached moderation result: {cache_key[:8]}...")


def moderate_with_cache(user_text: str, context: Optional[Dict] = None) -> Dict:
    """
    Cached version of moderate() function to prevent duplicate AWS API calls.
    
    Args:
        user_text: Text to moderate
        context: Optional context
        
    Returns:
        Dict: Moderation result
    """
    # Check cache first
    cached_result = get_cached_moderation(user_text, context)
    if cached_result is not None:
        logger.debug(f"Using cached moderation result for: {user_text[:50]}...")
        return cached_result
    
    # Import here to avoid circular imports
    from .moderation import moderate
    
    # Call the actual moderation function
    result = moderate(user_text, context)
    
    # Cache the result
    cache_moderation_result(user_text, result, context)
    
    return result


def get_cache_stats() -> Dict[str, int]:
    """
    Get cache statistics for monitoring.
    
    Returns:
        Dict: Cache statistics
    """
    request_cache = get_request_cache()
    
    with _cache_lock:
        return {
            'request_cache_size': len(request_cache),
            'global_cache_size': len(_global_cache)
        }


def clear_all_caches():
    """Clear all caches (useful for testing)."""
    clear_request_cache()
    
    with _cache_lock:
        _global_cache.clear()
    
    logger.info("All moderation caches cleared")
