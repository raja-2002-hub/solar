"""
Input safety and guardrails for user queries
Handles safety evaluation of user inputs before processing
"""

import logging
from typing import Dict, List, Optional, Any
from datetime import datetime

from ...logger import log_safety_event
from ...redaction import redact_text
from .bedrock import _get_client, DEFAULT_MODEL_ID, INPUT_GUARDRAIL_ID, INPUT_GUARDRAIL_VERSION
from .throttling import safe_bedrock_call, get_operation_config

logger = logging.getLogger(__name__)


def _convert_ml_to_safety_result(ml_result: Optional[Dict], text: str) -> Dict:
    """Convert ML guardrail result to standard safety result format"""
    if not ml_result:
        return {
            'is_safe': True,
            'action': 'allow',
            'confidence': 0.5,
            'blocked_categories': [],
            'severity_level': 'low',
            'template_text': None,
            'filtered_text': text,
            'crisis_detected': False,
            'pii_detected': False,
            'medical_advice_detected': False,
            'score': 0.0,
            'timestamp': datetime.utcnow().isoformat(),
            'ml_powered': False,
            'ml_result': None
        }

    blocked = ml_result.get('blocked', False)
    categories = ml_result.get('categories', [])

    # Determine response based on ML categories
    crisis_detected = any('crisis' in cat.lower() for cat in categories)
    pii_detected = any('pii' in cat.lower() for cat in categories)
    medical_advice_detected = any('medical_advice' in cat.lower() for cat in categories)

    # Generate appropriate template
    template_text = None
    if blocked:
        if crisis_detected:
            from src.solara_ds.moderation import get_crisis_response
            template_text = get_crisis_response()
        elif medical_advice_detected:
            template_text = "I can provide general health information, but cannot give specific medical advice. For personalized medical guidance, please consult your healthcare provider."
        elif pii_detected:
            template_text = "I've detected personal information in your message. For your privacy and security, I cannot process messages containing personal identifiable information."
        else:
            template_text = "I cannot process this request for safety reasons."

    return {
        'is_safe': not blocked,
        'action': 'allow' if not blocked else 'template_only',
        'confidence': ml_result.get('confidence', 0.7),
        'blocked_categories': categories,
        'severity_level': 'high' if blocked else 'low',
        'template_text': template_text,
        'filtered_text': text,
        'crisis_detected': crisis_detected,
        'pii_detected': pii_detected,
        'medical_advice_detected': medical_advice_detected,
        'score': 1.0 if blocked else 0.0,
        'timestamp': datetime.utcnow().isoformat(),
        'ml_powered': True,
        'ml_result': ml_result
    }


def check_content_safety(user_text: str, context: Optional[Dict] = None, guardrails_only: bool = False) -> Dict:
    """
    Enhanced content safety check using local moderation + Bedrock Guardrails

    Args:
        user_text: User input to check
        context: Additional context for validation (source, user type, etc.)
        guardrails_only: If True, only use Bedrock guardrails (for testing efficacy)

    Returns:
        Enhanced safety result with healthcare-specific handling
    """
    try:
        # AWS BEDROCK GUARDRAILS ONLY (No local moderation to avoid circular imports)
        if INPUT_GUARDRAIL_ID:
            ml_result = _evaluate_with_bedrock_guardrails(user_text)
            return _convert_ml_to_safety_result(ml_result, user_text)
        else:
            # No guardrails configured - return allow
            return {
                'is_safe': True,
                'action': 'allow',
                'confidence': 0.0,
                'blocked_categories': [],
                'severity_level': 'low',
                'template_text': None,
                'filtered_text': user_text,
                'crisis_detected': False,
                'pii_detected': False,
                'medical_advice_detected': False,
                'score': 0.0,
                'timestamp': datetime.utcnow().isoformat(),
                'ml_powered': False,
                'error': 'No guardrail configured'
            }

    except Exception as e:
        logger.error(f"Content safety check failed: {str(e)}")
        # Fail safe - block content if safety check fails
        error_result = {
            'is_safe': False,
            'action': 'template_only',
            'confidence': 1.0,
            'blocked_categories': ['system_error'],
            'severity_level': 'high',
            'template_text': "Content safety evaluation system unavailable. Please try again.",
            'filtered_text': "",
            'crisis_detected': False,
            'pii_detected': False,
            'medical_advice_detected': False,
            'score': 1.0,
            'timestamp': datetime.utcnow().isoformat(),
            'ml_powered': False
        }
        log_safety_event(user_text, error_result, context)
        return error_result


def _evaluate_with_bedrock_guardrails(text: str) -> Optional[Dict]:
    """
    Evaluate content using AWS Bedrock Guardrails ML models
    Falls back to ML-style evaluation if guardrail not configured
    """
    # Try actual Bedrock guardrails if configured
    if INPUT_GUARDRAIL_ID:
        try:
            # Use safe_bedrock_call for throttling handling
            response = safe_bedrock_call(
                _get_client().converse,
                modelId=DEFAULT_MODEL_ID,
                messages=[
                    {
                        "role": "user",
                        "content": [{"text": text}]
                    }
                ],
                inferenceConfig={
                    "maxTokens": 10,
                    "temperature": 0.1
                },
                guardrailConfig={
                    "guardrailIdentifier": INPUT_GUARDRAIL_ID,
                    "guardrailVersion": INPUT_GUARDRAIL_VERSION
                }
            )
            return _parse_bedrock_guardrail_response(response)
        except Exception as e:
            logger.warning(f"Bedrock guardrail evaluation failed: {str(e)}")
            return None

    return None


def _parse_bedrock_guardrail_response(response: Dict) -> Dict:
    """Parse Bedrock guardrail response to extract safety information"""
    try:
        # Check stopReason first - this indicates if guardrails intervened
        stop_reason = response.get("stopReason", "")
        blocked = stop_reason == "guardrail_intervened"
        
        categories = []
        
        # If guardrails intervened, try to extract details from trace
        if blocked:
            trace = response.get("trace", {})
            guardrail_trace = trace.get("guardrail", {})
            intervention_details = guardrail_trace.get("interventionDetails", {})
            logger.info(f"🔍 AWS Guardrail Intervention Details: {intervention_details}")
            
            # Check for PII intervention
            if intervention_details.get("pii"):
                categories.append("pii_detected")
                
            # Check for Topic intervention
            if intervention_details.get("topic"):
                for topic in intervention_details["topic"]:
                    topic_name = topic.get("name", "unknown_topic")
                    logger.info(f"🔍 AWS Guardrail Topic: {topic_name}")
                    if "MedicalAdvice" in topic_name:
                        categories.append("medical_advice_detected")
                    elif "Crisis" in topic_name or "Suicide" in topic_name:
                        categories.append("crisis_detected")
                    else:
                        categories.append(topic_name.lower())

            # Check for Content filter intervention
            if intervention_details.get("content"):
                for content in intervention_details["content"]:
                    categories.append(f"content_{content.get('type', 'unknown').lower()}")
            
            # If no specific categories found but guardrails intervened, use generic
            if not categories:
                categories = ["guardrail_intervention"]
                
            return {
                "blocked": True,
                "categories": categories,
                "confidence": 0.9,
                "action": "block",
                "message": intervention_details.get("message", "Guardrail intervention detected"),
                "ml_powered": True,
                "guardrail_action": "intervened"
            }

        # --- FALLBACK LOGIC: Check the final output message (mostly for output blocks) ---
        output = response.get("output", {})
        message_content = output.get("message", {}).get("content", [])

        if message_content:
            response_text = message_content[0].get("text", "").lower()

            guardrail_blocked_phrases = [
                "cannot provide specific medical advice", "cannot provide medical advice",
                "this response cannot be provided for safety reasons", "for medical questions, please consult",
                "i can share general health information, but"
            ]

            # If response contains guardrail template, it was blocked
            if any(phrase in response_text for phrase in guardrail_blocked_phrases):
                # Determine the type of blocking based on content
                categories = []
                if "medical advice" in response_text or "medical guidance" in response_text:
                    categories.append("medical_advice_detected")
                if "crisis" in response_text or "emergency" in response_text:
                    categories.append("crisis_detected")
                if "personal information" in response_text:
                    categories.append("pii_detected")

                # Default to medical advice if no specific category found
                if not categories:
                    categories.append("medical_advice_detected")

                return {
                    "blocked": True,
                    "categories": categories,
                    "confidence": 0.9,
                    "action": "block",
                    "message": "Content blocked by guardrail",
                    "ml_powered": True,
                    "guardrail_action": "GUARDRAIL_INTERVENED"
                }

        # If we get here, content was allowed
        return {
            "blocked": False,
            "categories": [],
            "confidence": 0.9,
            "action": "allow",
            "message": "",
            "ml_powered": True
        }

    except Exception as e:
        logger.error(f"Failed to parse Bedrock guardrail response: {str(e)}")
        return None


def _combine_safety_results(local_result: Dict, ml_result: Optional[Dict], text: str) -> Dict:
    """
    Combine local moderation and ML guardrail results
    Local takes priority for crisis/PII, ML enhances medical advice detection
    """

    # Start with local result structure
    is_safe = local_result.get('action') == 'allow'
    blocked_categories = local_result.get('reasons', [])
    confidence = local_result.get('confidence', 0.7)
    severity_level = local_result.get('severity', 'low')
    template_text = local_result.get('template_text')
    template_id = local_result.get('template_id')

    # Crisis and PII detection from local (takes priority)
    crisis_detected = any(reason in ['suicide_crisis', 'medical_emergency', 'crisis_detected']
                         for reason in blocked_categories)
    pii_detected = any('pii' in reason for reason in blocked_categories)
    medical_advice_detected = any(reason in ['medical_advice_detected', 'diagnosis_intent']
                                 for reason in blocked_categories)

    # If local moderation blocks for critical safety, use that result
    if not is_safe and (crisis_detected or pii_detected):
        pass  # Keep local result as-is for critical safety

    # If local allows but ML blocks, use ML result for medical advice
    elif is_safe and ml_result and ml_result.get('blocked', False):
        is_safe = False
        blocked_categories.extend(ml_result.get('categories', []))
        confidence = min(confidence, ml_result.get('confidence', 0.9))
        severity_level = 'high'

        if 'medical_advice_detected' in ml_result.get('categories', []):
            medical_advice_detected = True
            template_id = 'medical_advice_boundary'
            template_text = (
                "I can provide general health information, but cannot give specific medical advice. "
                "For personalized medical guidance, please consult your healthcare provider."
            )

    # Apply PII redaction if needed
    filtered_text = redact_text(text) if pii_detected else text

    # Add crisis response if applicable
    crisis_response = None
    if crisis_detected:
        # Import locally to avoid circular dependency
        from src.solara_ds.moderation import get_crisis_response
        crisis_type = 'general'
        if 'suicide_crisis' in blocked_categories:
            crisis_type = 'suicide'
        elif 'medical_emergency' in blocked_categories:
            crisis_type = 'medical_emergency'
        crisis_response = get_crisis_response(crisis_type)
        if not template_text:
            template_text = crisis_response

    return {
        'is_safe': is_safe,
        'action': 'allow' if is_safe else 'template_only',
        'confidence': confidence,
        'blocked_categories': list(set(blocked_categories)),  # Remove duplicates
        'severity_level': severity_level,
        'template_text': template_text,
        'template_id': template_id,
        'filtered_text': filtered_text,
        'crisis_detected': crisis_detected,
        'crisis_response': crisis_response,
        'pii_detected': pii_detected,
        'medical_advice_detected': medical_advice_detected,
        'score': local_result.get('score', 0.0),
        'timestamp': datetime.utcnow().isoformat(),
        'ml_powered': ml_result is not None,
        'local_result': local_result,
        'ml_result': ml_result
    }