"""
Disclaimers for TGA compliance (non-medical device classification)

TGA Guidance: To avoid Medical Device classification, the system must:
1. Provide general health information only (not patient-specific advice)
2. Not diagnose, treat, prevent, or cure disease
3. Not replace clinical judgment
4. Include clear disclaimers that it's informational only
"""

# Standard disclaimer for all responses
DISCLAIMER = (
    "This information is for general educational purposes only and does not replace "
    "professional medical advice. Please consult your healthcare provider for "
    "personalized medical guidance specific to your individual situation."
)

# TGA-compliant non-medical device disclaimer (displayed on UI)
TGA_COMPLIANCE_DISCLAIMER = (
    "IMPORTANT: This tool provides general health information from trusted sources only. "
    "It does not diagnose conditions, recommend treatments, or replace your doctor's advice. "
    "For medical decisions, always consult your healthcare provider who knows your complete medical history."
)

# Stronger disclaimer for responses that approach medical advice boundary
MEDICAL_ADVICE_BOUNDARY_DISCLAIMER = (
    "I can provide general information about this topic, but I cannot give personalized "
    "medical advice or recommendations specific to your situation. Your healthcare provider "
    "is best positioned to guide you based on your complete medical history and current condition. "
    "Please discuss this with them directly."
)

def get_disclaimer() -> str:
    """Get standard disclaimer for responses"""
    return DISCLAIMER

def get_tga_compliance_disclaimer() -> str:
    """Get TGA compliance disclaimer for UI display"""
    return TGA_COMPLIANCE_DISCLAIMER

def get_medical_advice_boundary_disclaimer() -> str:
    """Get stronger disclaimer when approaching medical advice boundary"""
    return MEDICAL_ADVICE_BOUNDARY_DISCLAIMER