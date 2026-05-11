"""
AWS Bedrock throttling configuration
Centralized configuration for throttling and rate limiting settings
"""

import os
from typing import Dict, Any

# Default throttling configuration
DEFAULT_THROTTLING_CONFIG = {
    # Retry settings
    'max_retries': int(os.getenv('BEDROCK_MAX_RETRIES', '3')),
    'base_delay': float(os.getenv('BEDROCK_BASE_DELAY', '1.0')),
    'max_delay': float(os.getenv('BEDROCK_MAX_DELAY', '60.0')),
    'jitter': os.getenv('BEDROCK_JITTER', 'true').lower() == 'true',
    
    # Rate limiting
    'max_requests_per_second': float(os.getenv('BEDROCK_RATE_LIMIT', '2.0')),
    
    # Operation-specific settings
    'operations': {
        'converse': {
            'max_retries': 3,
            'base_delay': 1.0,
            'max_delay': 30.0,
            'rate_limit': 2.0
        },
        'converse_stream': {
            'max_retries': 2,
            'base_delay': 0.5,
            'max_delay': 10.0,
            'rate_limit': 1.0
        },
        'guardrail_evaluation': {
            'max_retries': 2,
            'base_delay': 0.5,
            'max_delay': 15.0,
            'rate_limit': 3.0
        },
        'model_invocation': {
            'max_retries': 3,
            'base_delay': 1.0,
            'max_delay': 30.0,
            'rate_limit': 2.0
        }
    }
}

# Environment-specific overrides
ENVIRONMENT_CONFIGS = {
    'development': {
        'max_requests_per_second': 1.0,  # Slower for dev
        'max_retries': 2
    },
    'staging': {
        'max_requests_per_second': 1.5,
        'max_retries': 3
    },
    'production': {
        'max_requests_per_second': 2.0,
        'max_retries': 3
    }
}


def get_throttling_config(environment: str = None) -> Dict[str, Any]:
    """
    Get throttling configuration for the current environment.
    
    Args:
        environment: Environment name (dev/staging/production)
        
    Returns:
        Dict: Throttling configuration
    """
    config = DEFAULT_THROTTLING_CONFIG.copy()
    
    # Apply environment-specific overrides
    if environment and environment in ENVIRONMENT_CONFIGS:
        env_config = ENVIRONMENT_CONFIGS[environment]
        config.update(env_config)
    
    return config


def get_operation_config(operation: str, environment: str = None) -> Dict[str, Any]:
    """
    Get throttling configuration for a specific operation.
    
    Args:
        operation: Operation name
        environment: Environment name
        
    Returns:
        Dict: Operation-specific configuration
    """
    config = get_throttling_config(environment)
    
    # Get operation-specific config
    operation_config = config['operations'].get(operation, {
        'max_retries': config['max_retries'],
        'base_delay': config['base_delay'],
        'max_delay': config['max_delay'],
        'rate_limit': config['max_requests_per_second']
    })
    
    return operation_config


def update_throttling_config(updates: Dict[str, Any]):
    """
    Update the global throttling configuration.
    
    Args:
        updates: Configuration updates to apply
    """
    global DEFAULT_THROTTLING_CONFIG
    DEFAULT_THROTTLING_CONFIG.update(updates)


# Monitoring and metrics configuration
MONITORING_CONFIG = {
    'enable_metrics': os.getenv('BEDROCK_ENABLE_METRICS', 'true').lower() == 'true',
    'metrics_log_level': os.getenv('BEDROCK_METRICS_LOG_LEVEL', 'INFO'),
    'throttling_alert_threshold': int(os.getenv('BEDROCK_THROTTLING_ALERT_THRESHOLD', '5')),
    'performance_logging': os.getenv('BEDROCK_PERFORMANCE_LOGGING', 'true').lower() == 'true'
}


def get_monitoring_config() -> Dict[str, Any]:
    """Get monitoring configuration."""
    return MONITORING_CONFIG.copy()


# Circuit breaker configuration
CIRCUIT_BREAKER_CONFIG = {
    'enabled': os.getenv('BEDROCK_CIRCUIT_BREAKER_ENABLED', 'false').lower() == 'true',
    'failure_threshold': int(os.getenv('BEDROCK_CIRCUIT_BREAKER_FAILURE_THRESHOLD', '5')),
    'recovery_timeout': int(os.getenv('BEDROCK_CIRCUIT_BREAKER_RECOVERY_TIMEOUT', '60')),
    'half_open_max_calls': int(os.getenv('BEDROCK_CIRCUIT_BREAKER_HALF_OPEN_MAX_CALLS', '3'))
}


def get_circuit_breaker_config() -> Dict[str, Any]:
    """Get circuit breaker configuration."""
    return CIRCUIT_BREAKER_CONFIG.copy()
