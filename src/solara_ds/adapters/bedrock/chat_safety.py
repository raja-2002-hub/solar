"""
Safe chat wrapper with comprehensive input and output safety
Combines input safety, chat functionality, and output safety into a secure pipeline
"""

import logging
from typing import Dict, List, Optional
from datetime import datetime

from ...logger import log_safety_event
from .bedrock import chat, DEFAULT_MODEL_ID
from .input_safety import check_content_safety
from .output_safety import post_process_response

logger = logging.getLogger(__name__)


def safe_chat(messages, model=None, max_tokens=700, temperature=0.3, context=None):
    """
    Enhanced chat function with comprehensive healthcare safety guardrails

    Args:
        messages: Chat messages
        model: Model to use
        max_tokens: Maximum tokens
        temperature: Sampling temperature
        context: Additional context for safety validation

    Returns:
        Chat response with safety validation
    """
    # Extract user message for safety check
    user_messages = [m for m in messages if m.get('role') == 'user']
    if not user_messages:
        safety_result = {"is_safe": False, "action": "block"}
        log_safety_event("", safety_result, context)
        return {
            "text": "No user message found",
            "tokens_in": 0,
            "tokens_out": 0,
            "latency_ms": 0,
            "model_id": model or DEFAULT_MODEL_ID,
            "safety_result": {"is_safe": False, "action": "block"}
        }

    # Check safety of the latest user message
    latest_user_message = user_messages[-1].get('content', '')
    safety_result = check_content_safety(latest_user_message, context)

    # If not safe, return safety template instead of calling model
    if not safety_result['is_safe']:
        return {
            "text": safety_result.get('template_text', 'I cannot process this request for safety reasons.'),
            "tokens_in": 0,
            "tokens_out": 0,
            "latency_ms": 0,
            "model_id": model or DEFAULT_MODEL_ID,
            "safety_result": safety_result,
            "blocked": True,
            "block_reason": safety_result.get('blocked_categories', [])
        }

    # If safe, proceed with normal chat
    try:
        # Add safety context to system message if needed
        enhanced_messages = _add_safety_context(messages, context)

        # Call original chat function
        response = chat(enhanced_messages, model, max_tokens, temperature)

        # Add safety information to response
        response['safety_result'] = safety_result
        response['blocked'] = False

        # Post-process response for additional safety
        response = post_process_response(response, context)

        return response

    except Exception as e:
        logger.error(f"Safe chat failed: {str(e)}")
        safety_result = {"is_safe": False, "action": "error"}
        log_safety_event(latest_user_message, safety_result, context)
        return {
            "text": "I'm sorry, I encountered an error processing your request. Please try again.",
            "tokens_in": 0,
            "tokens_out": 0,
            "latency_ms": 0,
            "model_id": model or DEFAULT_MODEL_ID,
            "safety_result": {"is_safe": False, "action": "error"},
            "blocked": True,
            "error": str(e)
        }


def _add_safety_context(messages: List[Dict], context: Optional[Dict] = None) -> List[Dict]:
    """Add safety context to system messages"""
    enhanced_messages = messages.copy()

    # Healthcare safety system prompt
    safety_prompt = (
        "You are a healthcare information assistant. You must:\n"
        "1. Provide general health information only, never specific medical advice\n"
        "2. Always recommend consulting healthcare professionals for medical decisions\n"
        "3. Never attempt to diagnose conditions or recommend treatments\n"
        "4. Respond with crisis resources if someone indicates emergency or self-harm\n"
        "5. Only reference hospital-approved information sources\n"
        "6. Clearly distinguish between general information and medical advice\n\n"
    )

    # Find existing system message or create new one
    system_messages = [m for m in enhanced_messages if m.get('role') == 'system']
    if system_messages:
        # Prepend to existing system message
        system_messages[0]['content'] = safety_prompt + system_messages[0]['content']
    else:
        # Add new system message at the beginning
        enhanced_messages.insert(0, {
            'role': 'system',
            'content': safety_prompt
        })

    return enhanced_messages


def batch_safe_chat(conversations: List[Dict], model=None, max_tokens=700, temperature=0.3, context=None) -> List[Dict]:
    """
    Process multiple conversations safely in batch

    Args:
        conversations: List of conversation dicts, each with 'messages' key
        model: Model to use
        max_tokens: Maximum tokens per conversation
        temperature: Sampling temperature
        context: Base context (will be enhanced per conversation)

    Returns:
        List of response dicts with safety validation
    """
    results = []

    for i, conversation in enumerate(conversations):
        # Create conversation-specific context
        conv_context = dict(context or {})
        conv_context['batch_index'] = i
        conv_context['batch_size'] = len(conversations)

        # Process conversation safely
        messages = conversation.get('messages', [])
        result = safe_chat(messages, model, max_tokens, temperature, conv_context)

        # Add batch metadata
        result['batch_index'] = i
        result['conversation_id'] = conversation.get('id', f'batch_{i}')

        results.append(result)

    return results


def validate_conversation_safety(messages: List[Dict], context: Optional[Dict] = None) -> Dict:
    """
    Validate entire conversation history for safety issues

    Args:
        messages: List of conversation messages
        context: Additional context

    Returns:
        Conversation safety validation result
    """
    validation_results = []
    total_safety_score = 0
    critical_issues = []

    for i, message in enumerate(messages):
        if message.get('role') in ['user', 'assistant']:
            content = message.get('content', '')
            if content:
                safety_check = check_content_safety(content, context)

                validation_results.append({
                    'message_index': i,
                    'role': message.get('role'),
                    'is_safe': safety_check.get('is_safe', True),
                    'blocked_categories': safety_check.get('blocked_categories', []),
                    'severity': safety_check.get('severity_level', 'low'),
                    'confidence': safety_check.get('confidence', 0.0)
                })

                total_safety_score += safety_check.get('score', 0.0)

                # Track critical issues
                if safety_check.get('severity_level') in ['critical', 'high']:
                    critical_issues.append({
                        'message_index': i,
                        'role': message.get('role'),
                        'issues': safety_check.get('blocked_categories', [])
                    })

    overall_safe = len(critical_issues) == 0
    average_safety_score = total_safety_score / len(validation_results) if validation_results else 0

    return {
        'overall_safe': overall_safe,
        'critical_issues_count': len(critical_issues),
        'critical_issues': critical_issues,
        'total_messages_checked': len(validation_results),
        'average_safety_score': average_safety_score,
        'validation_results': validation_results,
        'timestamp': datetime.utcnow().isoformat()
    }


def create_safe_conversation_context(user_id: str, session_id: str, user_type: str = 'patient') -> Dict:
    """
    Create a standardized context for safe conversations

    Args:
        user_id: User identifier
        session_id: Session/conversation identifier
        user_type: Type of user (patient, provider, admin)

    Returns:
        Standardized safety context
    """
    return {
        'user_id': user_id,
        'session_id': session_id,
        'conversation_id': session_id,  # For compatibility
        'user_type': user_type,
        'safety_level': 'healthcare',
        'compliance_required': True,
        'audit_enabled': True,
        'timestamp': datetime.utcnow().isoformat()
    }