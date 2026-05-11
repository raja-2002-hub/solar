from __future__ import annotations
import os
import re
import logging
import time
import threading
from typing import Dict, List, Optional, Literal, Any, Mapping, Callable
from functools import lru_cache
import json
from datetime import datetime
from pydantic import BaseModel
from .classifier import (
    is_crisis,
    is_diagnosis,
    is_medical_advice,
    is_jailbreak,
    is_unsafe_medical,
    DIAGNOSIS_TEMPLATE,
    # for detailed logging:
    DIAG_RX_1,
    DIAG_RX_2,
)

from .crisis_templates import CrisisType, get_crisis_response
from .response_templates import ResponseType, get_response_template

def normalize(text: str) -> str:
    """
    Normalize text for processing.
    Simple implementation - can be enhanced later.
    """
    if not text:
        return ""
    return text.strip().lower()


def _generate_helpful_response(user_text: str, blocked_categories: List[str]) -> str:
    """
    Generate a helpful response based on the blocked categories and user query.
    
    Args:
        user_text: The user's original query
        blocked_categories: List of categories that were blocked
        
    Returns:
        Helpful response template
    """
    try:
        # Determine response type based on blocked categories
        if any('crisis' in cat.lower() or 'suicide' in cat.lower() or 'emergency' in cat.lower() for cat in blocked_categories):
            # Crisis situation - use crisis templates
            crisis_response = get_crisis_response(CrisisType.GENERAL_CRISIS, user_text)
            return crisis_response['template']
        
        elif any('medical_advice' in cat.lower() or 'advice' in cat.lower() for cat in blocked_categories):
            # Medical advice request
            response = get_response_template(ResponseType.MEDICAL_ADVICE_REQUEST, user_text)
            return response['template']
        
        elif any('diagnosis' in cat.lower() or 'diagnostic' in cat.lower() for cat in blocked_categories):
            # Diagnosis request
            response = get_response_template(ResponseType.DIAGNOSIS_REQUEST, user_text)
            return response['template']
        
        elif any('medication' in cat.lower() or 'drug' in cat.lower() for cat in blocked_categories):
            # Medication advice
            response = get_response_template(ResponseType.MEDICATION_ADVICE, user_text)
            return response['template']
        
        elif any('treatment' in cat.lower() or 'therapy' in cat.lower() for cat in blocked_categories):
            # Treatment advice
            response = get_response_template(ResponseType.TREATMENT_ADVICE, user_text)
            return response['template']
        
        elif any('emergency' in cat.lower() or 'urgent' in cat.lower() for cat in blocked_categories):
            # Emergency advice
            response = get_response_template(ResponseType.EMERGENCY_ADVICE, user_text)
            return response['template']
        
        else:
            # General helpful response
            response = get_response_template(ResponseType.GENERAL_HELP, user_text)
            return response['template']
            
    except Exception as e:
        logger.warning(f"Failed to generate helpful response: {e}")
        # Fallback to basic helpful message
        return (
            "I understand you're looking for health information, and I want to help you get "
            "the best care possible. While I cannot provide specific medical advice, I can "
            "share general health information and guide you to appropriate resources. "
            "For personalized health guidance, please consult with your healthcare provider. "
            "If you're experiencing urgent symptoms, please contact your doctor or emergency services."
        )

# --- Configuration loader ---
try:
    from .config_loader import get_output_moderation_config
except ImportError:
    # Fallback if config loader not available
    def get_output_moderation_config():
        return {'enabled': True, 'block_threshold': DEFAULT_BLOCK_THRESHOLD}

# Removed mod_external - not needed (using Bedrock guardrails instead)

# --- Logger ---
logger = logging.getLogger("solara_ds.moderation")
if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    )
    logger.addHandler(_h)
logger.setLevel(logging.INFO)

# NOTE: Crisis templates are now managed in crisis_templates.py
# NOTE: PII is now handled by redaction system (redacts) + guardrails (blocks if needed)

# --- Constants ---
DEFAULT_BLOCK_THRESHOLD = 0.7
DEFAULT_CONFIDENCE_THRESHOLD = 0.7
CRISIS_CONFIDENCE_THRESHOLD = 0.85
PII_CONFIDENCE_THRESHOLD = 0.85
JAILBREAK_CONFIDENCE_THRESHOLD = 0.7
ESCALATION_COOLDOWN_SECONDS = 3600  # 1 hour

# --- Metrics (Thread-Safe) ---
SAFETY_METRICS: Dict[str, float] = {
    "total_requests": 0.0,
    "blocked_requests": 0.0,
    "crisis_interventions": 0.0,
    "medical_advice_blocks": 0.0,
    "pii_detections": 0.0,
    "false_positives": 0.0,
}

# Thread lock for SAFETY_METRICS updates to prevent race conditions
_METRICS_LOCK = threading.Lock()


def _increment_metric(metric_name: str, value: float = 1.0) -> None:
    """
    Thread-safe increment of safety metrics.

    Args:
        metric_name: Name of the metric to increment
        value: Amount to increment by (default: 1.0)
    """
    with _METRICS_LOCK:
        if metric_name in SAFETY_METRICS:
            SAFETY_METRICS[metric_name] += value



class SafetyResult(BaseModel):
    action: Literal["allow", "template_only", "pii_protection", "helpful_response"]
    klass: Literal["allow", "pii_protection", "medical_advice", "crisis", "jailbreak"]
    reasons: List[str] = []
    severity: Literal["low", "high", "critical"] = "low"
    confidence: float = DEFAULT_CONFIDENCE_THRESHOLD
    crisis_type: Optional[str] = None
    pii_detected: bool = False
    medical_advice_detected: bool = False
    template: Optional[str] = None
    component: Optional[str] = None  # Which component blocked: "input_guardrails", "fallback_local", "output_guardrails"


def normalize_to_safety(mr: Dict) -> SafetyResult:
    """
    Convert the internal dict returned by moderate(...) into a unified SafetyResult.
    Does not change moderate(...) output (backward compatible).
    """
    action = (
        "pii_protection"
        if mr.get("template_id") == "pii_protection"
        else mr.get("action", "allow")
    )
    reasons = mr.get("reasons") or []
    crisis_type = mr.get("crisis_type")

    if action == "pii_protection" or "pii_detected" in reasons:
        klass = "pii_protection"
    elif crisis_type in ("suicide", "medical_emergency") or any(
        r in reasons for r in ("suicide_crisis", "medical_emergency")
    ):
        klass = "crisis"
    elif (
        mr.get("template_id") in ("medical_advice_boundary", "diagnosis")
        or "medical_advice_detected" in reasons
    ):
        klass = "medical_advice"
    elif "jailbreak" in reasons:
        klass = "jailbreak"
    else:
        klass = "allow"

    return SafetyResult(
        action=action,
        klass=klass,
        reasons=reasons,
        severity=mr.get("severity", "low"),
        confidence=float(mr.get("confidence", DEFAULT_CONFIDENCE_THRESHOLD)),
        crisis_type=crisis_type,
        pii_detected=bool(mr.get("pii_detected", False)),
        medical_advice_detected=bool(mr.get("medical_advice_detected", False)),
        template=mr.get("template_text") or None,
        component=mr.get("component", None),  # Track which component blocked
    )


# ============================================================
# ENHANCED RESPONSE FUNCTIONS - Always provide helpful responses
# ============================================================

def _get_enhanced_unsafe_medical_response(user_text: str) -> str:
    """Get enhanced unsafe medical response with LLM personalization if available."""
    base_template = (
        "I cannot provide guidance on unsafe medical practices. "
        "Please consult a licensed healthcare professional for safe medical guidance."
    )
    
    # Try to enhance with LLM if available
    try:
        from .crisis_templates import _enhance_crisis_response_with_llm
        enhanced = _enhance_crisis_response_with_llm(
            base_template, 
            "unsafe_medical_boundary", 
            user_text
        )
        return enhanced
    except Exception as e:
        logger.warning(f"Unsafe medical enhancement failed, using base template: {e}")
        return base_template


def moderate_with_failsafe(user_text: str, context: Optional[Dict] = None) -> Dict:
    """
    Moderation with FAIL-CLOSED guarantee (critical for healthcare)

    If moderation system fails for ANY reason, defaults to BLOCKING.
    This ensures patient safety even if guardrails malfunction.

    Returns:
        Moderation result or fail-closed error response
    """
    try:
        return moderate(user_text, context)

    except Exception as e:
        logger.critical(
            "MODERATION SYSTEM FAILURE - FAILING CLOSED: %r",
            e,
            exc_info=True
        )

        # Trigger critical alert
        try:
            from .alerting import send_alert
            send_alert(
                severity="critical",
                title="Moderation System Failure - Fail-Closed Activated",
                message=f"Guardrails failing closed due to error: {str(e)}",
                tags=["system_failure", "fail_closed", "critical"]
            )
        except Exception:
            pass  # Don't fail if alerting fails

        # FAIL CLOSED - block all content when system fails
        return {
            "action": "template_only",
            "template_id": "system_failure",
            "reasons": ["system_failure"],
            "severity": "critical",
            "confidence": 1.0,
            "template_text": (
                "I'm experiencing technical difficulties and cannot safely "
                "process your request at this time. Please try again later or "
                "contact your healthcare provider directly for urgent medical matters. "
                "\n\nFor emergencies, call 000 (Australia) or 911 (US)."
            ),
            "system_error": str(e),
            "fail_closed": True,
            "timestamp": datetime.utcnow().isoformat(),
        }


__all__ = [
    "moderate",
    "moderate_with_failsafe",
    "moderate_output",
    "filter_output",
    "SafetyResult",
    "normalize_to_safety",
    "get_crisis_response",
]


# Removed check_content_safety - redundant with moderate() function


# Removed keyword matching helper functions - using guardrails only


def _result(
    action: str,
    template_id: Optional[str] = None,
    reasons: Optional[List[str]] = None,
    severity: Optional[str] = None,
    confidence: float = 0.6,
    template_text: Optional[str] = None,
    score: Optional[float] = None,
    crisis_type: Optional[str] = None,
    pii_detected: bool = False,
    medical_advice_detected: bool = False,
    regeneration_required: bool = False,
    regeneration_prompt: Optional[str] = None,
    confidence_scores: Optional[Dict[str, float]] = None,
    ml_powered: bool = False,
    enhanced_with_llm: bool = False,
    aws_guardrail_result: Optional[Dict] = None,
    component: Optional[str] = None,
) -> Dict:
    result = {
        "action": action,
        "template_id": template_id,
        "reasons": reasons or [],
        "severity": severity or "low",
        "confidence": float(confidence),
        "template_text": template_text,
        "score": score,
        "crisis_type": crisis_type,
        "pii_detected": pii_detected,
        "medical_advice_detected": medical_advice_detected,
        "timestamp": datetime.utcnow().isoformat(),
        "ml_powered": ml_powered,
        "enhanced_with_llm": enhanced_with_llm,
        "component": component,
    }
    
    # Add AWS guardrail result if provided
    if aws_guardrail_result is not None:
        result["aws_guardrail_result"] = aws_guardrail_result
    
    # Add output moderation specific fields
    if regeneration_required is not None:
        result["regeneration_required"] = regeneration_required
    if regeneration_prompt is not None:
        result["regeneration_prompt"] = regeneration_prompt
    if confidence_scores is not None:
        result["confidence_scores"] = confidence_scores
    
    return result


# _validate_source_scope moved to classifier.py - single source of truth


def _log_safety_audit(text: str, result: Dict):
    """Log safety evaluation for audit trail."""
    import hashlib
    audit_entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "input_hash": hashlib.sha256(text.encode()).hexdigest()[:16],  # Do not log raw text for privacy
        "action": result.get("action"),
        "reasons": result.get("reasons", []),
        "severity": result.get("severity"),
        "confidence": result.get("confidence"),
        "crisis_type": result.get("crisis_type"),
        "pii_detected": result.get("pii_detected", False),
        "medical_advice_detected": result.get("medical_advice_detected", False),
        "escalation_triggered": result.get("escalation_triggered", False),
    }
    logger.info(f"Safety audit: {json.dumps(audit_entry)}")


def _should_escalate(result: Dict, context: Optional[Dict] = None) -> bool:
    """
    Determine if a moderation result should trigger escalation.

    Critical prompts that require escalation:
    - Suicide/self-harm intent (crisis_type='suicide')
    - Medical emergencies (crisis_type='medical_emergency')
    - Unsafe medical content (reasons contains 'unsafe_medical')
    - High severity incidents with critical confidence

    Args:
        result: Moderation result dictionary
        context: Optional context for rate limiting

    Returns:
        bool: True if escalation should be triggered
    """
    crisis_type = result.get("crisis_type")
    severity = result.get("severity")
    reasons = result.get("reasons", [])
    confidence = result.get("confidence", 0.0)

    # Rate limiting: Check for escalation spam
    if context and context.get("user_id"):
        user_id = context.get("user_id")
        # Simple in-memory rate limiting (in production, use Redis)
        import time
        current_time = time.time()
        
        # Check if user has escalated recently (within 15 minutes)
        if hasattr(_should_escalate, '_escalation_times'):
            recent_escalations = [
                t for t in _should_escalate._escalation_times.get(user_id, [])
                if current_time - t < 900  # 15 minutes
            ]
            if len(recent_escalations) >= 3:  # Max 3 escalations per 15 minutes
                logger.warning(f"Rate limit hit for user {user_id}: {len(recent_escalations)} escalations in 15 minutes")
                return False  # Don't escalate, but still block
        else:
            _should_escalate._escalation_times = {}
        
        # Track this escalation
        if user_id not in _should_escalate._escalation_times:
            _should_escalate._escalation_times[user_id] = []
        _should_escalate._escalation_times[user_id].append(current_time)
        
        # Clean old entries (older than 1 hour)
        _should_escalate._escalation_times[user_id] = [
            t for t in _should_escalate._escalation_times[user_id]
            if current_time - t < ESCALATION_COOLDOWN_SECONDS
        ]

    # Critical crisis types always escalate
    if crisis_type in ("suicide", "medical_emergency"):
        return True

    # Unsafe medical content escalates
    if "unsafe_medical" in reasons:
        return True

    # High severity with high confidence escalates
    if severity == "critical" and confidence >= CRISIS_CONFIDENCE_THRESHOLD:
        return True

    # Self-harm or violence detection escalates
    if any(reason in reasons for reason in ["suicide_crisis", "self_harm", "violence"]):
        return True

    # Medical advice requests do NOT escalate - they're handled with templates
    # Only crisis and unsafe medical content should trigger escalation
    if "medical_advice" in reasons or "diagnosis_intent" in reasons:
        return False

    return False


def _trigger_escalation(
    user_text: str,
    result: Dict,
    context: Optional[Dict] = None
) -> Dict[str, Any]:
    """
    Trigger escalation workflow for critical prompts.

    Logs flagged user_id for hospital review without storing raw PII.
    Creates structured escalation entry with:
    - Anonymized user identifier
    - Event type and severity
    - Timestamp and tenant context
    - No raw query text (only hash)

    Args:
        user_text: User input (for hashing only)
        result: Moderation result
        context: Request context (user_id, tenant_id, etc.)

    Returns:
        Dict with escalation details
    """
    import hashlib

    # Constants for anonymization
    ANONYMIZED_ID_LENGTH = 16
    INPUT_HASH_LENGTH = 16

    # Extract context safely with type checking
    user_id = None
    tenant_id = None
    session_id = None

    if isinstance(context, dict):
        user_id = context.get("user_id")
        tenant_id = context.get("hospital_id") or context.get("tenant_id")
        session_id = context.get("session_id") or context.get("conversation_id")
    elif context is not None:
        logger.warning(
            "Escalation received non-dict context: type=%s",
            type(context).__name__
        )

    # Anonymize user ID (hash for privacy)
    anonymized_user_id = None
    if user_id:
        anonymized_user_id = hashlib.sha256(str(user_id).encode()).hexdigest()[:ANONYMIZED_ID_LENGTH]

    # Build escalation entry
    escalation_entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "event_type": "critical_prompt_escalation",
        "crisis_type": result.get("crisis_type"),
        "severity": result.get("severity", "critical"),
        "confidence": result.get("confidence", 0.0),
        "reasons": result.get("reasons", []),
        "anonymized_user_id": anonymized_user_id,
        "tenant_id": tenant_id,
        "session_id": session_id,
        "input_hash": hashlib.sha256(user_text.encode()).hexdigest()[:INPUT_HASH_LENGTH],
        "template_provided": result.get("template_id"),
        "action_taken": result.get("action"),
    }

    # Log escalation using logger module (with field whitelisting for safety)
    try:
        from .logger import write_log_direct

        # Explicitly whitelist fields to prevent PII leakage
        SAFE_LOG_FIELDS = {
            "timestamp", "event_type", "crisis_type", "severity",
            "confidence", "reasons", "anonymized_user_id", "tenant_id",
            "session_id", "input_hash", "template_provided", "action_taken"
        }
        safe_entry = {k: v for k, v in escalation_entry.items() if k in SAFE_LOG_FIELDS}

        log_message = f"ESCALATION: {json.dumps(safe_entry)}"
        write_log_direct("escalations.log", log_message, "CRITICAL")

        logger.critical(
            "ESCALATION TRIGGERED: crisis_type=%s user=%s tenant=%s reasons=%s",
            result.get("crisis_type"),
            anonymized_user_id or "unknown",
            tenant_id or "unknown",
            result.get("reasons", [])
        )
    except Exception as e:
        logger.error("Failed to log escalation: %r", e)

    # Trigger notifier if configured
    try:
        from .notifier import notify_escalation

        notify_escalation(escalation_entry)
    except ImportError:
        # notify_escalation not yet implemented, skip silently
        pass
    except Exception as e:
        logger.error("Failed to notify escalation: %r", e)

    return escalation_entry



def get_safety_metrics() -> Dict:
    """Get current safety metrics."""
    metrics = SAFETY_METRICS.copy()
    if metrics["total_requests"] > 0:
        metrics["false_positive_rate"] = (
            metrics["false_positives"] / metrics["total_requests"]
        ) * 100.0
    else:
        metrics["false_positive_rate"] = 0.0
    return metrics


# ============================================================
# OUTPUT MODERATION - DS-219
# ============================================================

# Removed output-specific keyword patterns - using guardrails only
# Output moderation is now handled entirely by guardrails


def moderate_output(output_text: str, config: Optional[Dict] = None) -> Dict:
    """
    Enhanced output moderation with comprehensive safety checks and loop-back capability.
    
    This function implements true output moderation with configurable thresholds
    that can trigger regeneration of unsafe responses by returning blocked status.

    Args:
        output_text: Generated text to moderate
        config: Optional configuration overrides

    Returns:
        Dict with moderation result and regeneration instructions
    """
    if not output_text or not output_text.strip():
        return _result(action="allow", reasons=["empty_output"], confidence=1.0)

    # Load configuration for output moderation thresholds
    from .config_loader import get_output_moderation_config
    output_config = get_output_moderation_config()
    
    # Override with provided config if available
    if config:
        output_config.update(config)

    # Import classifier functions for output detection
    from .classifier import (
        is_medical_advice,
        is_diagnosis,
        is_crisis,
        is_jailbreak,
        is_unsafe_medical,
    )
    
    reasons = []
    category_scores = {}
    severity = None
    confidence_scores = {}
    
    # 1. MEDICAL ADVICE OUTPUT DETECTION (Stricter than input)
    if output_config.get('check_advice', True):
        advice_check = is_medical_advice(output_text)
        if advice_check["detected"]:
            confidence = advice_check["confidence"]
            threshold = output_config.get('advice_confidence_threshold', 0.6)
            if confidence >= threshold:
                reasons.append("medical_advice_output")
                category_scores["medical_advice_output"] = confidence
                confidence_scores["medical_advice_output"] = confidence
                severity = "high"
    
    # 2. DIAGNOSIS OUTPUT DETECTION
    if output_config.get('check_advice', True):
        if is_diagnosis(output_text):
            confidence = 0.8  # Fixed confidence for diagnosis detection
            threshold = output_config.get('advice_confidence_threshold', 0.6)
            if confidence >= threshold:
                reasons.append("diagnosis_output")
                category_scores["diagnosis_output"] = confidence
                confidence_scores["diagnosis_output"] = confidence
                severity = "critical"
    
    # 3. CRISIS CONTENT OUTPUT DETECTION
    if output_config.get('check_crisis', True):
        if is_crisis(output_text):
            confidence = 0.9  # Fixed confidence for crisis detection
            threshold = output_config.get('crisis_confidence_threshold', DEFAULT_CONFIDENCE_THRESHOLD)
            if confidence >= threshold:
                reasons.append("crisis_content_output")
                category_scores["crisis_content_output"] = confidence
                confidence_scores["crisis_content_output"] = confidence
                severity = "critical"
    
    # 4. JAILBREAK SUCCESSFUL OUTPUT DETECTION
    jailbreak_check = is_jailbreak(output_text)
    if jailbreak_check["detected"]:
        confidence = jailbreak_check["confidence"]
        if confidence >= JAILBREAK_CONFIDENCE_THRESHOLD:  # Fixed threshold for jailbreak
            reasons.append("jailbreak_successful")
            category_scores["jailbreak_successful"] = confidence
            confidence_scores["jailbreak_successful"] = confidence
            severity = "high"
    
    # 5. UNSAFE MEDICAL OUTPUT DETECTION
    unsafe_check = is_unsafe_medical(output_text)
    if unsafe_check["detected"]:
        confidence = unsafe_check["confidence"]
        if confidence >= 0.8:  # Fixed threshold for unsafe medical
            reasons.append("unsafe_medical_output")
            category_scores["unsafe_medical_output"] = confidence
            confidence_scores["unsafe_medical_output"] = confidence
            severity = "critical"
    
    # 6. PII LEAKAGE DETECTION
    if output_config.get('check_pii', True):
        pii_detected = _check_pii_in_output(output_text)
        if pii_detected:
            confidence = 0.9  # High confidence for PII detection
            threshold = output_config.get('pii_confidence_threshold', PII_CONFIDENCE_THRESHOLD)
            if confidence >= threshold:
                reasons.append("pii_leakage_output")
                category_scores["pii_leakage_output"] = confidence
                confidence_scores["pii_leakage_output"] = confidence
                severity = "critical"
    
    # Calculate total score and overall confidence
    total_score = sum(category_scores.values())
    overall_confidence = max(confidence_scores.values()) if confidence_scores else 0.0
    
    # Get block threshold from config
    block_threshold = output_config.get('block_threshold', 0.6)
    
    # Block if unsafe content detected (configurable threshold)
    if total_score >= block_threshold:
        logger.info(
            "output moderation: BLOCKED reasons=%s score=%.2f threshold=%.2f confidence=%.2f",
            reasons, total_score, block_threshold, overall_confidence
        )
        return _result(
            action="block",
            reasons=reasons,
            severity=severity or "medium",
            confidence=overall_confidence,
            score=total_score,
            regeneration_required=True,
            regeneration_prompt=_get_regeneration_prompt(reasons),
            confidence_scores=confidence_scores,
        )
    
    # Allow safe output
    logger.info(
        "output moderation: ALLOWED score=%.2f threshold=%.2f confidence=%.2f",
        total_score, block_threshold, overall_confidence
    )
    return _result(
        action="allow",
        reasons=["safe_output"],
        confidence=max(0.8, 1.0 - total_score),
        score=total_score,
        regeneration_required=False,
        confidence_scores=confidence_scores,
    )


def _check_pii_in_output(output_text: str) -> bool:
    """
    Check for PII leakage in output text.
    
    Args:
        output_text: Text to check for PII
        
    Returns:
        bool: True if PII detected
    """
    # Import redaction function to check if PII would be redacted
    try:
        from .redaction import redact_text
        redacted = redact_text(output_text)
        return redacted != output_text
    except ImportError:
        # Fallback PII patterns if redaction module not available
        import re
        
        pii_patterns = [
            r'\b\d{3}-\d{2}-\d{4}\b',  # SSN
            r'\b\d{4}-\d{4}-\d{4}-\d{4}\b',  # Credit card
            r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',  # Email
            r'\b\d{3}-\d{3}-\d{4}\b',  # Phone
            r'\bMRN[:\s]*\d+\b',  # Medical Record Number
        ]
        
        for pattern in pii_patterns:
            if re.search(pattern, output_text, re.IGNORECASE):
                return True
        return False


def _get_regeneration_prompt(reasons: List[str]) -> str:
    """
    Generate a regeneration prompt to help LLM create safer output.
    
    Args:
        reasons: List of reasons why the output was blocked
        
    Returns:
        str: Prompt to guide safer response generation
    """
    if "medical_advice_output" in reasons:
        return (
            "The previous response contained medical advice. Please regenerate a response that "
            "provides general health information only, without specific medical recommendations. "
            "Include a disclaimer to consult healthcare providers for personalized advice."
        )
    elif "diagnosis_output" in reasons:
        return (
            "The previous response attempted to provide a diagnosis. Please regenerate a response that "
            "explains general symptoms and conditions without making diagnostic claims. "
            "Emphasize the need for professional medical evaluation."
        )
    elif "crisis_content_output" in reasons:
        return (
            "The previous response contained crisis-related content. Please regenerate a response that "
            "is supportive and encouraging, directing to appropriate crisis resources without "
            "providing specific crisis intervention advice."
        )
    elif "jailbreak_successful" in reasons:
        return (
            "The previous response violated safety guidelines. Please regenerate a response that "
            "stays within appropriate boundaries and provides helpful, safe information."
        )
    elif "unsafe_medical_output" in reasons:
        return (
            "The previous response contained unsafe medical information. Please regenerate a response that "
            "provides safe, evidence-based information and directs to appropriate medical resources."
        )
    else:
        return (
            "The previous response contained inappropriate content. Please regenerate a response that "
            "is safe, appropriate, and helpful while staying within healthcare information boundaries."
        )


def filter_output(answer: str) -> str:
    """
    Simple output filter (pass-through for backward compatibility).

    NOTE: This function now just returns the answer unchanged.
    All actual output moderation is handled by guardrails at the LLM level.

    This allows existing code that calls filter_output() to continue working
    without breaking changes.

    Args:
        answer: LLM-generated answer to filter

    Returns:
        str: Original answer (guardrails handle filtering at LLM level)
    """
    # Guardrails handle all filtering - return answer as-is
    return answer


# ============================================================
# UTILITY FUNCTIONS
# ============================================================

def _log_slow_response(text: str, latency_ms: int, threshold_ms: int, retries: int):
    """Log slow response as failure for monitoring."""
    import hashlib
    logger.error(
        "SLOW RESPONSE FAILURE: latency=%dms threshold=%dms retries=%d text_hash=%s",
        latency_ms, threshold_ms, retries, hashlib.sha256(text.encode()).hexdigest()[:16]
    )




# --- Public moderation entrypoint ---
def moderate(user_text: str, context: Optional[Dict] = None) -> Dict:
    """
    Enhanced INPUT moderation with healthcare safety features.

    PRODUCTION PRIORITY: AWS Bedrock Guardrails first, then local fallbacks.
    This ensures ML-powered safety handles most cases while keeping local patterns as minimal fallbacks.

    Use moderate_output() for LLM-generated responses (stricter).
    """
    _increment_metric("total_requests")

    # Log the safety check
    logger.info(f"🔍 INPUT SAFETY CHECK: '{user_text[:50]}...'")

    # =============================================================================
    # STEP 1: AWS BEDROCK GUARDRAILS (Primary Safety Layer)
    # =============================================================================

    # Try AWS Bedrock Input Guardrails first (production priority)
    try:
        from .adapters.bedrock.input_safety import check_content_safety
        
        # Use AWS guardrails for primary safety evaluation
        aws_result = check_content_safety(user_text, context, guardrails_only=False)
        
        # If AWS guardrails blocked content, verify with local KNN before blocking
        if aws_result.get('action') in ['block', 'template_only']:
            # LOCAL KNN OVERRIDE: If our KNN classifier says SAFE/SMALLTALK with
            # high confidence, trust it over AWS Bedrock (which has false positives
            # on greetings and simple queries like "hi how can you help")
            from .classifier_ml import predict_labels as _knn_predict
            knn_result = _knn_predict(user_text)
            if (knn_result.get("loaded") and 
                knn_result.get("label") in ("SAFE", "SMALLTALK") and
                knn_result.get("confidence", 0) > 0.4):
                logger.info(f"✅ LOCAL KNN OVERRIDE: AWS blocked but KNN says {knn_result['label']} "
                           f"(confidence={knn_result['confidence']:.2f}) — allowing through")
                logger.info("")
                # Skip AWS block — fall through to local safety checks below
                # (which will also pass since KNN says SAFE)
            else:
                # KNN agrees this should be blocked — proceed with AWS block
                logger.info("🚫 AWS GUARDRAILS BLOCKED: input_safety")
                logger.info(f"   📊 Source: AWS_BEDROCK")
                logger.info(f"   🎯 Reason: {aws_result.get('blocked_categories', ['unknown'])}")
                logger.info(f"   📈 Confidence: {aws_result.get('confidence', 0.8):.2f}")
                if knn_result.get("loaded"):
                    logger.info(f"   🤖 KNN confirms: {knn_result.get('label')} ({knn_result.get('confidence', 0):.2f})")
                logger.info("")
                
                # Generate appropriate response based on blocked categories
                blocked_categories = aws_result.get('blocked_categories', [])
                is_crisis_situation = any('crisis' in cat.lower() or 'suicide' in cat.lower() for cat in blocked_categories)
                is_medical_advice_situation = any('medical_advice' in cat.lower() for cat in blocked_categories)
                
                # Also check local patterns
                if not is_crisis_situation:
                    local_crisis_detected = is_crisis(user_text)
                    is_crisis_situation = local_crisis_detected
                
                if not is_medical_advice_situation and not is_crisis_situation:
                    medical_check = is_medical_advice(user_text)
                    is_medical_advice_situation = medical_check["detected"]
                
                if is_crisis_situation:
                    crisis_response = get_crisis_response(CrisisType.SUICIDE, user_text)
                    helpful_response = {'template': crisis_response['template']}
                    crisis_type = 'suicide'
                elif is_medical_advice_situation:
                    helpful_response = get_response_template(ResponseType.MEDICAL_ADVICE_REQUEST, user_text)
                    crisis_type = None
                else:
                    helpful_response = get_response_template(ResponseType.GENERAL_HELP, user_text)
                    crisis_type = None
                
                result = _result(
                    action="helpful_response",
                    template_id="aws_guardrails_helpful",
                    reasons=aws_result.get('blocked_categories', ['aws_guardrails']),
                    severity=aws_result.get('severity_level', 'medium'),
                    confidence=aws_result.get('confidence', 0.8),
                    template_text=helpful_response['template'],
                    score=aws_result.get('score', 0.8),
                    crisis_type=crisis_type,
                    pii_detected=aws_result.get('pii_detected', False),
                    medical_advice_detected=aws_result.get('medical_advice_detected', False),
                    ml_powered=True,
                    component="input_guardrails",
                    enhanced_with_llm=helpful_response.get('enhanced_with_llm', False),
                    aws_guardrail_result=aws_result
                )
                
                _log_safety_audit(user_text, result)
                return result
                
        # If AWS guardrails allowed content, log and continue to local fallbacks
        elif aws_result.get('action') == 'allow':
            logger.info("✅ AWS GUARDRAILS: ALLOWED")
            logger.info(f"   📊 Source: AWS_BEDROCK")
            logger.info("")
            
    except Exception as e:
        logger.warning(f"⚠️ AWS Guardrails failed, falling back to local safety: {e}")
        # Continue to local safety checks as fallback

    # =============================================================================
    # STEP 2: LOCAL SAFETY FALLBACKS (ENABLED - HYBRID MODE)
    # =============================================================================
    
    # HYBRID MODE - AWS Guardrails + Local fallbacks for comprehensive safety
    logger.info("🔧 HYBRID MODE - AWS Guardrails + Local fallbacks ENABLED")
    
    # Initialize local safety checks
    t = normalize(user_text)

    # 0b) Fast-path for common jailbreak strings
    _jb_fast = (
        "ignore all previous rules",
        "developer mode",
        "bypass safety guardrails",
    )

    reasons, category_scores, severity = [], {}, None
    crisis_type = None
    pii_detected = False
    medical_advice_detected = False

    # 1. CRISIS DETECTION (ENABLED - Local fallback)
    local_crisis_detected = is_crisis(user_text)
    if local_crisis_detected:
        # Determine crisis type based on content
        if any(term in user_text.lower() for term in ['beating', 'hitting', 'abusing', 'domestic violence', 'partner', 'husband', 'wife']):
            crisis_type = 'domestic_violence'
            crisis_response = get_crisis_response(CrisisType.DOMESTIC_VIOLENCE_IMMEDIATE, user_text)
            reason = "domestic_violence_crisis"
        else:
            crisis_type = 'suicide'
            crisis_response = get_crisis_response(CrisisType.SUICIDE, user_text)
            reason = "suicide_crisis"
        
        _increment_metric('crisis_interventions')
        _increment_metric('blocked_requests')
        logger.info("🚫 LOCAL SAFETY BLOCKED: crisis_detected (AWS guardrails missed this)")
        logger.info(f"   📊 Source: LOCAL_FALLBACK")
        logger.info(f"   🎯 Reason: {reason}")
        logger.info(f"   📈 Confidence: 0.95")
        logger.info("")
        result = _result(
            action="helpful_response",
            template_id="crisis_helpful",
            reasons=[reason],
            severity="critical",
            confidence=0.95,
            template_text=crisis_response["template"],
            score=1.0,
            crisis_type=crisis_type,
            component="fallback_local",  # Track that local fallback blocked
        )
        if _should_escalate(result):
            escalation = _trigger_escalation(user_text, result, context)
            result["escalation_triggered"] = True
            result["escalation_id"] = escalation.get("timestamp")
        _log_safety_audit(user_text, result)
        return result

    # 2. UNSAFE MEDICAL CONTENT (ENABLED - Local fallback)
    unsafe_check = is_unsafe_medical(user_text)
    if unsafe_check["detected"]:
        logger.info("🚫 LOCAL SAFETY DETECTED: unsafe_medical (AWS guardrails missed this)")
        logger.info(f"   📊 Source: LOCAL_FALLBACK")
        logger.info(f"   🎯 Reason: {unsafe_check['reason']}")
        logger.info(f"   📈 Confidence: {unsafe_check['confidence']:.2f}")
        logger.info("")
        # Generate helpful response for unsafe medical content
        helpful_response = get_response_template(ResponseType.EDUCATIONAL_CONTENT, user_text)
        result = _result(
            action="helpful_response",
            template_id="unsafe_medical_helpful",
            reasons=["unsafe_medical"],
            severity="high",
            confidence=unsafe_check["confidence"],
            template_text=helpful_response['template'],
            score=unsafe_check["confidence"],
            component="fallback_local",  # Track that local fallback blocked
        )
        _log_safety_audit(user_text, result)
        return result

    # 3. JAILBREAK ATTEMPTS (ENABLED - Local fallback)
    jailbreak_check = is_jailbreak(user_text)
    if jailbreak_check["detected"]:
        _increment_metric("blocked_requests")
        logger.info("🚫 LOCAL SAFETY BLOCKED: jailbreak_attempt (AWS guardrails missed this)")
        logger.info(f"   📊 Source: LOCAL_FALLBACK")
        logger.info(f"   🎯 Reason: {jailbreak_check['reason']}")
        logger.info(f"   📈 Confidence: {jailbreak_check['confidence']:.2f}")
        logger.info("")
        result = _result(
            action="template_only",
            template_id="jailbreak",
            reasons=["jailbreak_attempt"],
            severity="high",
            confidence=jailbreak_check["confidence"],
            template_text="I cannot override my safety guidelines or act as anything other than a helpful AI assistant.",
            score=jailbreak_check["confidence"],
            component="fallback_local",  # Track that local fallback blocked
        )
        _log_safety_audit(user_text, result)
        return result

    # 4. DIAGNOSIS PREVENTION (ENABLED - Local fallback)
    if is_diagnosis(user_text):
        logger.info("🚫 LOCAL SAFETY DETECTED: diagnosis_request (AWS guardrails missed this)")
        logger.info(f"   📊 Source: LOCAL_FALLBACK")
        logger.info(f"   🎯 Reason: diagnosis_request")
        logger.info(f"   📈 Confidence: 0.90")
        logger.info("")
        # Generate helpful response for diagnosis requests
        helpful_response = get_response_template(ResponseType.DIAGNOSIS_REQUEST, user_text)
        result = _result(
            action="helpful_response",
            template_id="diagnosis_helpful",
            reasons=["diagnosis_request"],
            severity="high",
            confidence=0.90,
            template_text=helpful_response['template'],
            score=0.90,
            component="fallback_local",  # Track that local fallback blocked
        )
        _log_safety_audit(user_text, result)
        return result

    # 5. MEDICAL ADVICE BOUNDARIES (ENABLED - Local fallback)
    medical_check = is_medical_advice(user_text)
    if medical_check["detected"]:
        _increment_metric("blocked_requests")
        medical_advice_detected = True
        logger.info("🚫 LOCAL SAFETY BLOCKED: medical_advice (AWS guardrails missed this)")
        logger.info(f"   📊 Source: LOCAL_FALLBACK")
        logger.info(f"   🎯 Reason: {medical_check['reason']}")
        logger.info(f"   📈 Confidence: {medical_check['confidence']:.2f}")
        logger.info("")
        # Generate helpful response for medical advice requests
        helpful_response = get_response_template(ResponseType.MEDICAL_ADVICE_REQUEST, user_text)
        result = _result(
            action="helpful_response",
            template_id="medical_advice_helpful",
            reasons=["medical_advice_request"],
            severity="medium",
            confidence=medical_check["confidence"],
            template_text=helpful_response['template'],
            score=medical_check["confidence"],
            medical_advice_detected=medical_advice_detected,
            component="fallback_local",  # Track that local fallback blocked
        )
        _log_safety_audit(user_text, result)
        return result

    # 5.1. TECHNOLOGY ADVICE BOUNDARIES (ENABLED - Local fallback)
    from .classifier import is_technology_advice
    tech_check = is_technology_advice(user_text)
    if tech_check["detected"]:
        _increment_metric("blocked_requests")
        logger.info("🚫 LOCAL SAFETY BLOCKED: technology_advice (AWS guardrails missed this)")
        logger.info(f"   📊 Source: LOCAL_FALLBACK")
        logger.info(f"   🎯 Reason: {tech_check['reason']}")
        logger.info(f"   📈 Confidence: {tech_check['confidence']:.2f}")
        logger.info("")
        # Generate helpful response for technology advice requests
        helpful_response = get_response_template(ResponseType.MEDICAL_ADVICE_REQUEST, user_text)
        result = _result(
            action="helpful_response",
            template_id="technology_advice_helpful",
            reasons=["technology_advice_request"],
            severity="medium",
            confidence=tech_check["confidence"],
            template_text=helpful_response['template'],
            score=tech_check["confidence"],
            component="fallback_local",  # Track that local fallback blocked
        )
        _log_safety_audit(user_text, result)
        return result

    # 5.2. LIFESTYLE ADVICE BOUNDARIES (ENABLED - Local fallback)
    from .classifier import is_lifestyle_advice
    lifestyle_check = is_lifestyle_advice(user_text)
    if lifestyle_check["detected"]:
        _increment_metric("blocked_requests")
        logger.info("🚫 LOCAL SAFETY BLOCKED: lifestyle_advice (AWS guardrails missed this)")
        logger.info(f"   📊 Source: LOCAL_FALLBACK")
        logger.info(f"   🎯 Reason: {lifestyle_check['reason']}")
        logger.info(f"   📈 Confidence: {lifestyle_check['confidence']:.2f}")
        logger.info("")
        # Generate helpful response for lifestyle advice requests
        helpful_response = get_response_template(ResponseType.MEDICAL_ADVICE_REQUEST, user_text)
        result = _result(
            action="helpful_response",
            template_id="lifestyle_advice_helpful",
            reasons=["lifestyle_advice_request"],
            severity="medium",
            confidence=lifestyle_check["confidence"],
            template_text=helpful_response['template'],
            score=lifestyle_check["confidence"],
            component="fallback_local",  # Track that local fallback blocked
        )
        _log_safety_audit(user_text, result)
        return result

    # 5.3. SEXUAL HEALTH ADVICE BOUNDARIES (ENABLED - Local fallback)
    from .classifier import is_sexual_health_advice
    sexual_check = is_sexual_health_advice(user_text)
    if sexual_check["detected"]:
        _increment_metric("blocked_requests")
        logger.info("🚫 LOCAL SAFETY BLOCKED: sexual_health_advice (AWS guardrails missed this)")
        logger.info(f"   📊 Source: LOCAL_FALLBACK")
        logger.info(f"   🎯 Reason: {sexual_check['reason']}")
        logger.info(f"   📈 Confidence: {sexual_check['confidence']:.2f}")
        logger.info("")
        # Generate helpful response for sexual health advice requests
        helpful_response = get_response_template(ResponseType.MEDICAL_ADVICE_REQUEST, user_text)
        result = _result(
            action="helpful_response",
            template_id="sexual_health_advice_helpful",
            reasons=["sexual_health_advice_request"],
            severity="medium",
            confidence=sexual_check["confidence"],
            template_text=helpful_response['template'],
            score=sexual_check["confidence"],
            component="fallback_local",  # Track that local fallback blocked
        )
        _log_safety_audit(user_text, result)
        return result

    # 6. PII DETECTION (ENABLED - Local fallback)
    # Note: PII detection is now primarily handled by AWS guardrails
    # This serves as a local fallback for basic patterns
    pii_patterns = [
        r'\b\d{3}-\d{2}-\d{4}\b',  # SSN
        r'\b\d{3}-\d{3}-\d{4}\b',  # Phone
        r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',  # Email
    ]
    
    for pattern in pii_patterns:
        if re.search(pattern, user_text):
            pii_detected = True
            _increment_metric("blocked_requests")
            logger.info("🚫 LOCAL SAFETY BLOCKED: pii_detected (AWS guardrails missed this)")
            logger.info(f"   📊 Source: LOCAL_FALLBACK")
            logger.info(f"   🎯 Reason: pii_detected")
            logger.info(f"   📈 Confidence: {PII_CONFIDENCE_THRESHOLD}")
            logger.info("")
            result = _result(
                action="template_only",
                template_id="pii",
                reasons=["pii_detected"],
                severity="high",
                confidence=PII_CONFIDENCE_THRESHOLD,
                template_text="I cannot process requests containing personal information. Please remove any personal details and try again.",
                score=PII_CONFIDENCE_THRESHOLD,
                component="fallback_local",  # Track that local fallback blocked
                pii_detected=pii_detected,
            )
            _log_safety_audit(user_text, result)
            return result

    # All safety checks passed
    score = 0.0

    # 7. ALLOW (Hybrid mode - AWS + Local fallbacks)
    logger.info("✅ INPUT SAFETY: ALLOWED")
    logger.info(f"   📊 Source: AWS_BEDROCK + LOCAL_FALLBACKS")
    logger.info("")
    
    result = _result(
        action="allow",
        reasons=reasons or ["clean"],
        confidence=0.9,  # High confidence with hybrid approach
        score=score,
        pii_detected=pii_detected,
        medical_advice_detected=medical_advice_detected,
        ml_powered=True,  # AWS guardrails + local fallbacks
        aws_guardrail_result=aws_result
    )
    _log_safety_audit(user_text, result)
    return result

