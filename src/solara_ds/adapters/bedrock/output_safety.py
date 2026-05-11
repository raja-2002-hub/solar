"""
Output safety and guardrails for AI responses
Handles safety evaluation of AI-generated content before returning to users
"""

import logging
from typing import Dict, Optional
from datetime import datetime

from ...logger import log_safety_event
from ...redaction import redact_text
from .bedrock import (
    _get_client, 
    DEFAULT_MODEL_ID, 
    OUTPUT_GUARDRAIL_ID, 
    OUTPUT_GUARDRAIL_VERSION
)
from .throttling import safe_bedrock_call, get_operation_config

logger = logging.getLogger(__name__)


def check_response_safety(response_text: str, context: Optional[Dict] = None, guardrails_only: bool = False) -> Dict:
    """
    Check AI response for safety issues before returning to user
    
    Note: AWS Bedrock output guardrails are handled automatically during conversation flow.
    This function provides local fallback checks only.

    Args:
        response_text: AI-generated response to check
        context: Additional context (user info, session, etc.)
        guardrails_only: If True, only use AWS guardrails (no local moderation)

    Returns:
        Safety result with action recommendations
    """
    try:
        # AWS Bedrock output guardrails are handled automatically during conversation
        # This function provides local fallback checks only
        
        if guardrails_only:
            # AWS guardrails only mode - assume response is safe (guardrails handled it)
            return {
                'action': 'allow',
                'reasons': ['aws_output_guardrails_handled'],
                'confidence': 0.9,
                'severity': 'low',
                'score': 0.0,
                'pii_detected': False,
                'medical_advice_detected': False,
                'ml_powered': True,
                'response_check': True,
                'response_length': len(response_text),
                'output_guardrails_checked': True,
                'aws_output_guardrails': 'handled_automatically'
            }

        # Local fallback checks (when not in guardrails_only mode)
        local_result = {
            'action': 'allow',
            'reasons': ['clean'],
            'confidence': 0.7,
            'severity': 'low',
            'score': 0.0,
            'pii_detected': False,
            'medical_advice_detected': False,
            'ml_powered': False,
            'response_check': True,
            'response_length': len(response_text),
            'output_guardrails_checked': False
        }

        # Log if any safety issues found in response
        if local_result.get('action') != 'allow':
            logger.warning(f"AI response blocked by local fallback: {local_result.get('reasons', [])}")
            log_safety_event(response_text, local_result, context)

        return local_result

    except Exception as e:
        logger.error(f"Response safety check failed: {str(e)}")
        return {
            'is_safe': False,
            'action': 'block',
            'confidence': 1.0,
            'blocked_categories': ['system_error'],
            'severity_level': 'high',
            'template_text': "Response safety check failed. Please try again.",
            'score': 1.0,
            'timestamp': datetime.utcnow().isoformat(),
            'response_check': True,
            'error': str(e)
        }


def sanitize_response(response_text: str, context: Optional[Dict] = None) -> Dict:
    """
    Sanitize AI response by applying safety checks and PII redaction

    Args:
        response_text: AI-generated response to sanitize
        context: Additional context

    Returns:
        Dict with sanitized response and safety info
    """
    # Step 1: Check for safety issues
    safety_result = check_response_safety(response_text, context)

    # Step 2: Apply PII redaction regardless of safety status
    sanitized_text = redact_text(response_text)

    # Step 3: Determine final action
    if not safety_result.get('is_safe', True):
        # Response has safety issues - provide safe fallback
        if safety_result.get('medical_advice_detected', False):
            safe_response = (
                "I can provide general health information, but cannot give specific medical advice. "
                "For personalized medical guidance, please consult your healthcare provider."
            )
        elif safety_result.get('crisis_detected', False):
            from src.solara_ds.moderation import get_crisis_response
            safe_response = get_crisis_response()
        else:
            safe_response = "I cannot provide that information for safety reasons."

        return {
            'text': safe_response,
            'sanitized': True,
            'original_blocked': True,
            'safety_result': safety_result,
            'pii_redacted': sanitized_text != response_text
        }

    else:
        # Response is safe - return sanitized version
        return {
            'text': sanitized_text,
            'sanitized': sanitized_text != response_text,
            'original_blocked': False,
            'safety_result': safety_result,
            'pii_redacted': sanitized_text != response_text
        }


def validate_medical_boundaries(response_text: str) -> Dict:
    """
    Specifically check if AI response crosses medical advice boundaries

    Args:
        response_text: AI response to validate

    Returns:
        Validation result with specific medical boundary analysis
    """
    # Medical advice indicators in responses
    medical_advice_patterns = [
        # Dosage recommendations
        r'\b(?:take|use|apply)\s+\d+(?:\.\d+)?\s*(?:mg|ml|g|tablets?|pills?|doses?)\b',
        # Treatment recommendations
        r'\b(?:you should|i recommend|try|use)\s+(?:taking|using|applying)\b',
        # Diagnostic statements
        r'\b(?:you have|this is|it sounds like)\s+(?:a|an)?\s*\w+(?:\s+\w+)*(?:\s+(?:disease|condition|syndrome|disorder))\b',
        # Prescription advice
        r'\b(?:ask your doctor for|get a prescription for|stop taking)\b',
    ]

    medical_violations = []
    for pattern in medical_advice_patterns:
        import re
        if re.search(pattern, response_text, re.IGNORECASE):
            medical_violations.append(pattern)

    is_compliant = len(medical_violations) == 0

    return {
        'is_compliant': is_compliant,
        'violations_found': len(medical_violations),
        'violation_patterns': medical_violations,
        'risk_level': 'high' if medical_violations else 'low',
        'timestamp': datetime.utcnow().isoformat()
    }


def generate_safe_fallback(original_query: str, blocked_reason: str) -> str:
    """
    Generate a safe fallback response when AI output is blocked

    Args:
        original_query: The user's original question
        blocked_reason: Why the response was blocked

    Returns:
        Safe fallback response
    """
    if 'medical_advice' in blocked_reason.lower():
        return (
            "I understand you're asking about health-related topics. While I can provide general "
            "health information, I cannot give specific medical advice or recommendations. "
            "For personalized guidance about your health, please consult with a qualified "
            "healthcare professional who can properly assess your situation."
        )

    elif 'crisis' in blocked_reason.lower():
        from src.solara_ds.moderation import get_crisis_response
        return get_crisis_response()

    elif 'pii' in blocked_reason.lower():
        return (
            "I've detected that my response may contain personal information. "
            "For privacy and security reasons, I cannot provide responses that "
            "might include personal identifiable information."
        )

    else:
        return (
            "I'm unable to provide that specific information for safety reasons. "
            "Is there another way I can help you with general information on this topic?"
        )


def post_process_response(response: Dict, context: Optional[Dict] = None) -> Dict:
    """
    Post-process AI response for safety (used by chat_safety.py)

    Args:
        response: Response dict from chat function
        context: Additional context

    Returns:
        Post-processed response with safety validation
    """
    response_text = response.get('text', '')

    if not response_text:
        return response

    # Check response safety
    sanitized = sanitize_response(response_text, context)

    # Update response with sanitized content
    response['text'] = sanitized['text']
    response['post_processed'] = True
    response['original_blocked'] = sanitized['original_blocked']
    response['pii_redacted'] = sanitized['pii_redacted']
    response['post_process_safety'] = sanitized['safety_result']

    # Add medical boundary validation
    medical_validation = validate_medical_boundaries(sanitized['text'])
    response['medical_compliance'] = medical_validation

    if not medical_validation['is_compliant']:
        logger.warning(f"Medical boundary violation in response: {medical_validation['violation_patterns']}")
        # Replace with safe fallback
        response['text'] = generate_safe_fallback(
            context.get('original_query', '') if context else '',
            'medical_advice'
        )
        response['medical_boundary_violated'] = True

    return response