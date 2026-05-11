"""
AWS Bedrock adapter with comprehensive healthcare safety guardrails

This module provides secure chat functionality with multi-layered safety:
- Input safety: Validates user queries before processing
- Output safety: Validates AI responses before returning to users
- Compliance: TGA compliance monitoring and reporting
- Configuration: Guardrail setup and management

Public API:
    Core chat functions:
        - chat(): Basic Bedrock chat
        - safe_chat(): Full safety-wrapped chat (recommended)

    Safety functions:
        - check_content_safety(): Validate input content
        - check_response_safety(): Validate output content

    Configuration:
        - configure_healthcare_guardrail(): Setup AWS guardrails
        - validate_tga_compliance(): Check compliance status
        - get_healthcare_safety_metrics(): Get safety metrics
"""

# Core chat functionality
from .bedrock import chat
from .chat_safety import (
    safe_chat,
    batch_safe_chat,
    validate_conversation_safety,
    create_safe_conversation_context,
)

# Safety functions
from .input_safety import check_content_safety
from .output_safety import (
    check_response_safety,
    sanitize_response,
    validate_medical_boundaries,
    generate_safe_fallback,
)

# Configuration and compliance
from .guardrails_config import (
    configure_healthcare_guardrail,
    configure_input_guardrail,
    configure_output_guardrail,
    validate_tga_compliance,
    get_healthcare_safety_metrics,
    get_guardrail_configuration,
    update_guardrail_config,
    get_compliance_report,
)

# Version and metadata
__version__ = "1.0.0"
__author__ = "Healthcare AI Safety Team"

# Public API exports
__all__ = [
    # Core functions (most commonly used)
    "chat",
    "safe_chat",
    "check_content_safety",
    # Extended safety functions
    "check_response_safety",
    "sanitize_response",
    "validate_medical_boundaries",
    "generate_safe_fallback",
    # Batch processing
    "batch_safe_chat",
    "validate_conversation_safety",
    "create_safe_conversation_context",
    # Configuration and compliance
    "configure_healthcare_guardrail",
    "validate_tga_compliance",
    "get_healthcare_safety_metrics",
    "get_guardrail_configuration",
    "update_guardrail_config",
    "get_compliance_report",
]


# Backwards compatibility - maintain old import paths
# This allows existing code to keep working during migration
def __getattr__(name):
    """Provide backwards compatibility for old imports"""
    import warnings

    # Map old function names to new ones if needed
    compatibility_map = {
        # Add any function renames here if needed
    }

    if name in compatibility_map:
        warnings.warn(
            f"Importing {name} is deprecated. Use {compatibility_map[name]} instead.",
            DeprecationWarning,
            stacklevel=2,
        )
        return globals()[compatibility_map[name]]

    raise AttributeError(f"module '{__name__}' has no attribute '{name}'")
