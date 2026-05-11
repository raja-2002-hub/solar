"""
AWS Bedrock throttling and rate limiting utilities
Handles throttling errors with exponential backoff and retry logic
"""

import time
import random
import logging
from typing import Dict, Any, Optional, Callable
from functools import wraps
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

# AWS Bedrock throttling error codes
THROTTLING_ERROR_CODES = {
    'ThrottlingException',
    'TooManyRequestsException', 
    'RequestLimitExceeded',
    'ServiceUnavailable',
    'InternalServerError'
}

# Rate limiting configuration
DEFAULT_MAX_RETRIES = 3
DEFAULT_BASE_DELAY = 1.0  # seconds
DEFAULT_MAX_DELAY = 60.0   # seconds
DEFAULT_JITTER = True


def is_throttling_error(error: Exception) -> bool:
    """
    Check if an error is a throttling-related error that should be retried.
    
    Args:
        error: The exception to check
        
    Returns:
        bool: True if the error is throttling-related
    """
    if isinstance(error, ClientError):
        error_code = error.response.get('Error', {}).get('Code', '')
        return error_code in THROTTLING_ERROR_CODES
    
    # Check for other common throttling indicators (be more specific)
    error_str = str(error).lower()
    throttling_indicators = [
        'throttlingexception',
        'throttling exception',
        'rate limit',
        'too many requests',
        'service unavailable'
    ]
    
    # Only check for internal server error if it's from AWS
    if 'internal server error' in error_str and 'aws' in error_str:
        throttling_indicators.append('internal server error')
    
    return any(indicator in error_str for indicator in throttling_indicators)


def calculate_backoff_delay(attempt: int, base_delay: float = DEFAULT_BASE_DELAY, 
                          max_delay: float = DEFAULT_MAX_DELAY, jitter: bool = DEFAULT_JITTER) -> float:
    """
    Calculate exponential backoff delay with jitter.
    
    Args:
        attempt: Current attempt number (0-based)
        base_delay: Base delay in seconds
        max_delay: Maximum delay in seconds
        jitter: Whether to add random jitter
        
    Returns:
        float: Delay in seconds
    """
    # Exponential backoff: base_delay * (2 ^ attempt)
    delay = base_delay * (2 ** attempt)
    
    # Cap at max_delay
    delay = min(delay, max_delay)
    
    # Add jitter to prevent thundering herd
    if jitter:
        jitter_amount = delay * 0.1  # 10% jitter
        delay += random.uniform(-jitter_amount, jitter_amount)
    
    return max(0, delay)


def retry_with_backoff(max_retries: int = DEFAULT_MAX_RETRIES,
                      base_delay: float = DEFAULT_BASE_DELAY,
                      max_delay: float = DEFAULT_MAX_DELAY,
                      jitter: bool = DEFAULT_JITTER):
    """
    Decorator for retrying functions with exponential backoff on throttling errors.
    
    Args:
        max_retries: Maximum number of retry attempts
        base_delay: Base delay in seconds
        max_delay: Maximum delay in seconds
        jitter: Whether to add random jitter
    """
    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            
            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    last_exception = e
                    
                    # Check if this is a throttling error
                    if not is_throttling_error(e):
                        logger.error(f"Non-throttling error in {func.__name__}: {e}")
                        raise e
                    
                    # If this is the last attempt, raise the exception
                    if attempt >= max_retries:
                        logger.error(f"Max retries ({max_retries}) exceeded for {func.__name__}: {e}")
                        raise e
                    
                    # Calculate delay and wait
                    delay = calculate_backoff_delay(attempt, base_delay, max_delay, jitter)
                    logger.warning(f"Throttling error in {func.__name__} (attempt {attempt + 1}/{max_retries + 1}): {e}. Retrying in {delay:.2f}s")
                    time.sleep(delay)
            
            # This should never be reached, but just in case
            raise last_exception
        
        return wrapper
    return decorator


class RateLimiter:
    """
    Simple rate limiter to prevent overwhelming AWS Bedrock with requests.
    """
    
    def __init__(self, max_requests_per_second: float = 2.0):
        """
        Initialize rate limiter.
        
        Args:
            max_requests_per_second: Maximum requests per second allowed
        """
        self.max_requests_per_second = max_requests_per_second
        self.min_interval = 1.0 / max_requests_per_second
        self.last_request_time = 0.0
    
    def wait_if_needed(self):
        """
        Wait if necessary to respect rate limits.
        """
        current_time = time.time()
        time_since_last = current_time - self.last_request_time
        
        if time_since_last < self.min_interval:
            sleep_time = self.min_interval - time_since_last
            logger.debug(f"Rate limiting: sleeping for {sleep_time:.3f}s")
            time.sleep(sleep_time)
        
        self.last_request_time = time.time()


# Global rate limiter instance
_rate_limiter = RateLimiter(max_requests_per_second=2.0)


def get_rate_limiter() -> RateLimiter:
    """Get the global rate limiter instance."""
    return _rate_limiter


def set_rate_limit(max_requests_per_second: float):
    """
    Set the global rate limit.
    
    Args:
        max_requests_per_second: Maximum requests per second
    """
    global _rate_limiter
    _rate_limiter = RateLimiter(max_requests_per_second)
    logger.info(f"Rate limit set to {max_requests_per_second} requests per second")


def safe_bedrock_call(func: Callable, *args, **kwargs) -> Any:
    """
    Safely call a Bedrock function with throttling handling and rate limiting.
    
    Args:
        func: The Bedrock function to call
        *args: Function arguments
        **kwargs: Function keyword arguments
        
    Returns:
        The function result
        
    Raises:
        Exception: If all retries are exhausted
    """
    # Apply rate limiting
    _rate_limiter.wait_if_needed()
    
    # Apply retry logic with exponential backoff
    @retry_with_backoff(max_retries=3, base_delay=1.0, max_delay=30.0)
    def _call_with_retry():
        return func(*args, **kwargs)
    
    return _call_with_retry()


def log_throttling_metrics(operation: str, attempt: int, delay: float, success: bool):
    """
    Log throttling metrics for monitoring.
    
    Args:
        operation: The operation being performed
        attempt: The attempt number
        delay: The delay applied
        success: Whether the operation succeeded
    """
    logger.info(f"Throttling metrics - Operation: {operation}, Attempt: {attempt}, "
               f"Delay: {delay:.2f}s, Success: {success}")


# Configuration for different Bedrock operations
BEDROCK_OPERATION_CONFIGS = {
    'converse': {
        'max_retries': 3,
        'base_delay': 1.0,
        'max_delay': 30.0,
        'rate_limit': 2.0  # requests per second
    },
    'converse_stream': {
        'max_retries': 2,
        'base_delay': 0.5,
        'max_delay': 10.0,
        'rate_limit': 1.0  # requests per second
    },
    'guardrail_evaluation': {
        'max_retries': 2,
        'base_delay': 0.5,
        'max_delay': 15.0,
        'rate_limit': 3.0  # requests per second
    }
}


def get_operation_config(operation: str) -> Dict[str, Any]:
    """
    Get throttling configuration for a specific Bedrock operation.
    
    Args:
        operation: The operation name
        
    Returns:
        Dict: Configuration for the operation
    """
    return BEDROCK_OPERATION_CONFIGS.get(operation, {
        'max_retries': DEFAULT_MAX_RETRIES,
        'base_delay': DEFAULT_BASE_DELAY,
        'max_delay': DEFAULT_MAX_DELAY,
        'rate_limit': 2.0
    })
