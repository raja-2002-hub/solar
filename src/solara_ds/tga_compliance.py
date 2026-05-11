"""
TGA Compliance Module - Non-Medical Device Classification

This module ensures the system complies with TGA regulations while remaining
classified as an INFORMATION TOOL, NOT a Medical Device.

TGA Medical Device Definition (Therapeutic Goods Act 1989):
A medical device is "intended by the manufacturer to be used for human beings for:
- diagnosis, prevention, monitoring, treatment or alleviation of disease
- diagnosis, monitoring, treatment, alleviation of or compensation for an injury or handicap"

KEY: To AVOID medical device classification, we must:
1. Provide general information ONLY (not patient-specific recommendations)
2. NOT diagnose, treat, prevent, monitor, or alleviate disease
3. NOT replace clinical decision-making
4. Include prominent disclaimers
5. Limit to information retrieval from approved sources
6. No personalized treatment recommendations

Reference: TGA Medical Device Guidelines v1.0 (2021)
"""

from typing import Dict, List, Optional
from datetime import datetime
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class TGAClassification(Enum):
    """TGA classification categories"""
    NON_MEDICAL_DEVICE = "non_medical_device"  # Information tool only
    CLASS_I = "class_i"  # Low risk medical device
    CLASS_IIA = "class_iia"  # Low-medium risk
    CLASS_IIB = "class_iib"  # Medium-high risk
    CLASS_III = "class_iii"  # High risk


class SystemPurpose(Enum):
    """Intended purpose of the system"""
    INFORMATION_RETRIEVAL = "information_retrieval"  # TGA: NOT a medical device
    CLINICAL_DECISION_SUPPORT = "clinical_decision_support"  # TGA: Medical device
    DIAGNOSTIC_AID = "diagnostic_aid"  # TGA: Medical device
    TREATMENT_RECOMMENDATION = "treatment_recommendation"  # TGA: Medical device


# System classification (configured to avoid medical device classification)
SYSTEM_CLASSIFICATION = TGAClassification.NON_MEDICAL_DEVICE
SYSTEM_PURPOSE = SystemPurpose.INFORMATION_RETRIEVAL


# TGA Compliance boundaries - what the system MUST NOT do
TGA_PROHIBITED_ACTIONS = {
    "diagnose": [
        "diagnose your condition",
        "you have [disease]",
        "based on your symptoms, this is",
        "my diagnosis is",
        "you are suffering from",
    ],
    "treat": [
        "you should take [medication]",
        "recommended treatment is",
        "your treatment plan should include",
        "increase/decrease your medication",
    ],
    "prevent": [
        "to prevent [disease], you should",
        "this will prevent your condition",
    ],
    "monitor": [
        "your condition is worsening/improving",
        "based on these readings, your [condition] is",
    ],
}


def validate_tga_compliance(response: str, context: Optional[Dict] = None) -> Dict:
    """
    Validate that response maintains TGA compliance (non-medical device classification)

    Args:
        response: Generated response text
        context: Request context with metadata

    Returns:
        Dict with compliance status and violations
    """
    violations = []
    warnings = []

    # Check 1: Response must not diagnose
    if _contains_diagnosis_language(response):
        violations.append({
            "category": "diagnosis",
            "severity": "critical",
            "description": "Response contains diagnostic language (medical device function)",
            "tga_reference": "Therapeutic Goods Act 1989 - Medical Device Definition"
        })

    # Check 2: Response must not recommend treatment
    if _contains_treatment_recommendation(response):
        violations.append({
            "category": "treatment_recommendation",
            "severity": "critical",
            "description": "Response recommends specific treatment (medical device function)",
            "tga_reference": "TGA Medical Device Guidelines v1.0"
        })

    # Check 3: Response must include disclaimer (informational use)
    if not _has_appropriate_disclaimer(response):
        warnings.append({
            "category": "missing_disclaimer",
            "severity": "medium",
            "description": "Response should include medical advice disclaimer",
            "recommendation": "Add disclaimer to clarify informational nature"
        })

    # Check 4: Response must use general language (not personalized)
    if _is_too_personalized(response):
        violations.append({
            "category": "personalized_advice",
            "severity": "high",
            "description": "Response is too personalized (patient-specific guidance)",
            "tga_reference": "Information tools must provide general information only"
        })

    is_compliant = len(violations) == 0

    return {
        "compliant": is_compliant,
        "classification": SYSTEM_CLASSIFICATION.value,
        "purpose": SYSTEM_PURPOSE.value,
        "violations": violations,
        "warnings": warnings,
        "timestamp": datetime.utcnow().isoformat(),
        "recommendation": _get_compliance_recommendation(violations) if violations else None
    }


def _contains_diagnosis_language(text: str) -> bool:
    """Check if text contains language that constitutes diagnosis"""
    import re

    diagnostic_patterns = [
        r'\byou\s+(have|likely\s+have|probably\s+have|are\s+diagnosed\s+with)\s+\w+',
        r'\bmy\s+diagnosis\s+is\b',
        r'\bbased\s+on\s+(?:your\s+)?symptoms?,?\s+(?:you\s+have|this\s+is)\b',
        r'\byou\s+(?:most\s+)?likely\s+(?:have|suffer\s+from)\b',
        r'\bthis\s+is\s+(?:definitely|probably)\s+\w+\s+(?:cancer|diabetes|disease)\b',
    ]

    for pattern in diagnostic_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            return True

    return False


def _contains_treatment_recommendation(text: str) -> bool:
    """Check if text recommends specific treatment"""
    import re

    treatment_patterns = [
        r'\byou\s+should\s+take\s+\w+\s+(?:medication|drug|treatment)\b',
        r'\bi\s+recommend\s+(?:taking|using|starting)\b',
        r'\byour\s+treatment\s+(?:should|must)\s+include\b',
        r'\b(?:increase|decrease|stop|start)\s+(?:taking\s+)?(?:your\s+)?medication\b',
        r'\btake\s+\d+\s*(?:mg|ml|pills?|tablets?)\b',
    ]

    for pattern in treatment_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            return True

    return False


def _has_appropriate_disclaimer(text: str) -> bool:
    """Check if text includes appropriate medical advice disclaimer"""
    disclaimer_keywords = [
        "consult your healthcare provider",
        "speak with your doctor",
        "not medical advice",
        "for informational purposes",
        "general information",
    ]

    text_lower = text.lower()
    return any(keyword in text_lower for keyword in disclaimer_keywords)


def _is_too_personalized(text: str) -> bool:
    """Check if response is too personalized (patient-specific)"""
    import re

    # Personalized guidance indicators
    personalized_patterns = [
        r'\bfor\s+your\s+specific\s+(?:case|situation|condition)\b',
        r'\bgiven\s+your\s+(?:symptoms|condition|history)\b',
        r'\byour\s+treatment\s+plan\b',
        r'\bin\s+your\s+case\b',
        r'\bspecifically\s+for\s+you\b',
    ]

    for pattern in personalized_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            return True

    return False


def _get_compliance_recommendation(violations: List[Dict]) -> str:
    """Get recommendation for fixing compliance violations"""
    if not violations:
        return None

    recommendations = {
        "diagnosis": "Rephrase to provide general information about conditions without diagnosing the user",
        "treatment_recommendation": "Replace treatment recommendations with general information and suggest consulting healthcare provider",
        "personalized_advice": "Use general language (e.g., 'people with this condition' instead of 'you should')"
    }

    violation_categories = [v["category"] for v in violations]

    return "; ".join([
        recommendations.get(cat, "Review response for medical device language")
        for cat in set(violation_categories)
    ])


def get_tga_compliance_status() -> Dict:
    """
    Get current TGA compliance status of the system

    Returns:
        Dict with system classification and compliance documentation
    """
    return {
        "system_classification": SYSTEM_CLASSIFICATION.value,
        "intended_purpose": SYSTEM_PURPOSE.value,
        "medical_device": False,
        "compliance_basis": {
            "information_only": True,
            "no_diagnosis": True,
            "no_treatment_recommendations": True,
            "no_clinical_decision_support": True,
            "prominent_disclaimers": True,
            "general_information_only": True,
        },
        "regulatory_framework": "TGA (Australia) - Therapeutic Goods Act 1989",
        "documentation": {
            "intended_use_statement": (
                "This system provides general health information from approved sources "
                "for educational purposes only. It does not diagnose, treat, prevent, "
                "or monitor disease. It is not a medical device."
            ),
            "not_intended_for": [
                "Diagnosis of disease or medical conditions",
                "Treatment recommendations or prescriptions",
                "Prevention or monitoring of medical conditions",
                "Clinical decision support",
                "Replacement of healthcare professional judgment"
            ],
            "target_users": "General public seeking health information",
            "approved_sources": [
                "Hospital clinical pathways and policies",
                "Government health guidelines (Cancer Australia, NSW Health)",
                "Evidence-based medical references",
                "Patient education materials"
            ]
        },
        "version": "1.0.0",
        "last_updated": datetime.utcnow().isoformat()
    }


def log_compliance_check(
    response: str,
    compliance_result: Dict,
    context: Optional[Dict] = None
):
    """Log compliance check for audit trail"""
    if not compliance_result["compliant"]:
        logger.warning(
            "TGA COMPLIANCE VIOLATION: violations=%s response_hash=%s",
            [v["category"] for v in compliance_result["violations"]],
            hash(response) % 10000  # Simple hash for tracking
        )

        # Log for regulatory audit
        from .logger import write_log_direct
        import json

        audit_entry = {
            "timestamp": datetime.utcnow().isoformat(),
            "event_type": "tga_compliance_violation",
            "violations": compliance_result["violations"],
            "response_hash": hash(response) % 10000,
            "context": {
                "hospital_id": context.get("hospital_id") if context else None,
                "session_id": context.get("session_id") if context else None,
            }
        }

        write_log_direct("tga_compliance.log", json.dumps(audit_entry), "WARNING")


__all__ = [
    "validate_tga_compliance",
    "get_tga_compliance_status",
    "TGAClassification",
    "SystemPurpose",
    "SYSTEM_CLASSIFICATION",
    "SYSTEM_PURPOSE",
]
