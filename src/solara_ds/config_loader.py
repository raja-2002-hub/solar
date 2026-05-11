"""
Configuration loader for moderation system.

Loads settings from config/moderation.yaml with fallbacks to environment
variables and defaults.
"""
from __future__ import annotations
import os
import yaml
from pathlib import Path
from typing import Dict, Any, Optional
from functools import lru_cache
import logging

logger = logging.getLogger("solara_ds.config_loader")


def _find_config_file() -> Optional[Path]:
    """Find the moderation.yaml config file."""
    # Try multiple possible locations
    possible_paths = [
        Path("config/moderation.yaml"),
        Path("../config/moderation.yaml"),
        Path(__file__).parent.parent.parent / "config" / "moderation.yaml",
    ]

    for path in possible_paths:
        if path.exists():
            return path

    return None


@lru_cache(maxsize=1)
def load_config() -> Dict[str, Any]:
    """
    Load moderation configuration from YAML file with fallbacks.

    Priority order:
    1. Environment variables (highest)
    2. config/moderation.yaml
    3. Default values (fallback)

    Returns:
        Dict containing all configuration settings
    """
    config_file = _find_config_file()

    if config_file:
        try:
            with open(config_file, 'r') as f:
                config = yaml.safe_load(f) or {}
            logger.info(f"Loaded configuration from {config_file}")
        except Exception as e:
            logger.warning(f"Failed to load config file: {e}. Using defaults.")
            config = {}
    else:
        logger.warning("Config file not found. Using defaults.")
        config = {}

    # Apply defaults for missing keys
    defaults = {
        'loop_control': {
            'max_retries': 3,
            'latency_threshold_ms': 5000,
            'enabled': True,
        },
        # INPUT MODERATION: More permissive to allow legitimate medical questions
        'input_moderation': {
            'block_threshold': 0.5,
            'crisis_confidence_threshold': 0.85,  # High threshold - only block clear crisis
            'advice_confidence_threshold': 0.8,   # HIGHER (0.8) - allow questions about treatment
            'pii_confidence_threshold': 0.9,      # High threshold - strict PII blocking
            'diagnosis_confidence_threshold': 0.8, # High threshold - allow symptom questions
        },
        # OUTPUT MODERATION: Stricter to prevent unsafe LLM responses
        'output_moderation': {
            'enabled': True,
            'block_threshold': 0.6,                # LOWER (0.6) - stricter than input
            'advice_confidence_threshold': 0.6,    # LOWER (0.6) - block any advice-like output
            'crisis_confidence_threshold': 0.7,    # LOWER - stricter crisis detection
            'pii_confidence_threshold': 0.85,      # Lower - catch potential PII leakage
            'check_advice': True,
            'check_crisis': True,
            'check_pii': True,
            'max_retries': 3,                      # Maximum regeneration attempts
            'max_latency_ms': 5000,               # Maximum total time for output moderation
            'progressive_constraints': True,       # Apply stricter constraints on retries
            'early_termination': True,            # Stop early for critical issues
        },
        'external_moderation': {
            'enabled': False,
            'timeout_seconds': 2.0,
            'fallback_to_local': True,
        },
        'safety_metrics': {
            'track_false_positives': True,
            'max_false_positive_rate': 5.0,
            'audit_logging': True,
        },
        'features': {
            'negation_detection': True,
            'context_aware': True,
            'source_validation': True,
            'output_moderation': True,
            'loop_control': True,
        },
        'performance': {
            'enable_caching': True,
            'cache_size': 256,
        },
        'development': {
            'debug_logging': False,
            'log_all_decisions': True,
            'verbose_reasons': True,
            'dry_run': False,
        },
    }

    # Merge defaults with loaded config
    for section, values in defaults.items():
        if section not in config:
            config[section] = {}
        for key, default_value in values.items():
            if key not in config[section]:
                config[section][key] = default_value

    # Override with environment variables (highest priority)
    env_overrides = {
        'MODERATION_MAX_RETRIES': ('loop_control', 'max_retries', int),
        'MODERATION_LATENCY_THRESHOLD_MS': ('loop_control', 'latency_threshold_ms', int),
        'USE_EXTERNAL_MODERATION': ('external_moderation', 'enabled', lambda x: x == '1'),
        'DEBUG_MODERATION': ('development', 'debug_logging', lambda x: x == '1'),
        'DRY_RUN_MODERATION': ('development', 'dry_run', lambda x: x == '1'),
    }

    for env_var, (section, key, converter) in env_overrides.items():
        value = os.getenv(env_var)
        if value is not None:
            try:
                config[section][key] = converter(value)
                logger.debug(f"Override {section}.{key} from env: {config[section][key]}")
            except Exception as e:
                logger.warning(f"Failed to parse env var {env_var}: {e}")

    return config


def get_loop_control_config() -> Dict[str, Any]:
    """Get loop control configuration."""
    config = load_config()
    return config.get('loop_control', {})


def get_input_moderation_config() -> Dict[str, Any]:
    """Get input moderation configuration."""
    config = load_config()
    return config.get('input_moderation', {})


def get_output_moderation_config() -> Dict[str, Any]:
    """Get output moderation configuration."""
    config = load_config()
    return config.get('output_moderation', {})


def is_feature_enabled(feature_name: str) -> bool:
    """Check if a feature is enabled."""
    config = load_config()
    features = config.get('features', {})
    return features.get(feature_name, False)


def reload_config():
    """Force reload configuration (useful for testing)."""
    load_config.cache_clear()
    return load_config()


__all__ = [
    'load_config',
    'get_loop_control_config',
    'get_input_moderation_config',
    'get_output_moderation_config',
    'is_feature_enabled',
    'reload_config',
]
