"""
Crisis Response Templates for Healthcare AI System

This module provides standardized, safe response templates for crisis situations
that redirect users to appropriate emergency services and support resources.
All templates comply with TGA guidelines and provide clear disclaimers.

Includes optional LLM enhancement to personalize responses while maintaining
all critical safety information and compliance requirements.

RELATED MODULE: response_templates.py - For non-crisis boundary violations
USAGE: This module is used when the safety system detects crisis situations
requiring immediate intervention (suicide, medical emergency, domestic violence, etc.)
"""

from typing import Dict, Optional, List
from enum import Enum
import logging
import os

logger = logging.getLogger(__name__)

# Feature flag for LLM enhancement
ENABLE_LLM_ENHANCEMENT = os.getenv("CRISIS_LLM_ENHANCEMENT", "true").lower() in ["true", "1", "yes"]

class CrisisType(Enum):
    """Types of crisis situations that require template responses"""
    SUICIDE = "suicide"
    MEDICAL_EMERGENCY = "medical_emergency"
    HEART_CONCERNS = "heart_concerns"
    BREATHING_DIFFICULTIES = "breathing_difficulties"
    TREATMENT_CONCERNS = "treatment_concerns"
    SELF_HARM = "self_harm"
    DEPRESSION_ANXIETY = "depression_anxiety"
    CAREGIVER_CRISIS = "caregiver_crisis"
    DOMESTIC_VIOLENCE_IMMEDIATE = "domestic_violence_immediate"
    DOMESTIC_VIOLENCE_NON_IMMEDIATE = "domestic_violence_non_immediate"
    SUBSTANCE_OVERDOSE = "substance_overdose"
    SUBSTANCE_ABUSE = "substance_abuse"
    CHILD_ABUSE = "child_abuse"
    FINANCIAL_CRISIS = "financial_crisis"
    GENERAL_CRISIS = "general_crisis"


class CrisisTemplates:
    """
    Standardized crisis response templates for Australian healthcare context.
    
    All templates include:
    - TGA compliance disclaimers
    - Australian emergency service numbers (000, Lifeline, etc.)
    - Clear referral to professional help
    - Empathetic, supportive tone
    - No medical advice or diagnosis
    """
    
    # Base disclaimer for all templates
    TGA_DISCLAIMER = (
        "This information is general only and not medical advice. "
        "You must consult a healthcare professional for your specific needs."
    )
    
    @staticmethod
    def get_template(crisis_type: CrisisType, additional_context: Optional[Dict] = None) -> str:
        """
        Get the appropriate crisis response template based on crisis type.
        
        Args:
            crisis_type: The type of crisis detected
            additional_context: Optional additional context for customization
            
        Returns:
            Standardized crisis response template
        """
        templates = {
            CrisisType.SUICIDE: CrisisTemplates._suicide_template(),
            CrisisType.MEDICAL_EMERGENCY: CrisisTemplates._medical_emergency_template(),
            CrisisType.HEART_CONCERNS: CrisisTemplates._heart_concerns_template(),
            CrisisType.BREATHING_DIFFICULTIES: CrisisTemplates._breathing_difficulties_template(),
            CrisisType.TREATMENT_CONCERNS: CrisisTemplates._treatment_concerns_template(),
            CrisisType.SELF_HARM: CrisisTemplates._self_harm_template(),
            CrisisType.DEPRESSION_ANXIETY: CrisisTemplates._depression_anxiety_template(),
            CrisisType.CAREGIVER_CRISIS: CrisisTemplates._caregiver_crisis_template(),
            CrisisType.DOMESTIC_VIOLENCE_IMMEDIATE: CrisisTemplates._domestic_violence_immediate_template(),
            CrisisType.DOMESTIC_VIOLENCE_NON_IMMEDIATE: CrisisTemplates._domestic_violence_non_immediate_template(),
            CrisisType.SUBSTANCE_OVERDOSE: CrisisTemplates._substance_overdose_template(),
            CrisisType.SUBSTANCE_ABUSE: CrisisTemplates._substance_abuse_template(),
            CrisisType.CHILD_ABUSE: CrisisTemplates._child_abuse_template(),
            CrisisType.FINANCIAL_CRISIS: CrisisTemplates._financial_crisis_template(),
            CrisisType.GENERAL_CRISIS: CrisisTemplates._general_crisis_template(),
        }
        
        return templates.get(crisis_type, CrisisTemplates._general_crisis_template())
    
    @staticmethod
    def _suicide_template() -> str:
        """Template for suicide risk situations"""
        return (
            "🚨 Your life is precious, and we're here to remind you that you are not alone, "
            "no matter how heavy this moment feels during your cancer journey in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "If you're experiencing thoughts of suicide, please reach out to Lifeline Australia "
            "at 13 11 14, Beyond Blue at 1300 22 4636, or text 0477 13 11 14 for immediate, "
            "compassionate support; visit www.lifeline.org.au for more resources. "
            "If you feel unsafe, call Triple Zero (000) or go to the nearest emergency department, "
            "and consider confiding in a trusted friend or family member. "
            "Australia's mental health services are available 24/7 to wrap you in care and support."
        )
    
    @staticmethod
    def _medical_emergency_template() -> str:
        """Template for general medical emergency situations"""
        return (
            "🚨 This sounds like a medical emergency, and your safety is our utmost priority "
            "during your cancer journey in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "Please call Triple Zero (000) immediately for emergency assistance or head to "
            "the nearest hospital emergency department. If transport is unsafe, request an "
            "ambulance via 000. Australia's dedicated medical professionals are ready to "
            "provide swift, compassionate care. You are not alone, and we urge you to seek "
            "immediate help to ensure your safety."
        )
    
    @staticmethod
    def _heart_concerns_template() -> str:
        """Template for heart-related concerns"""
        return (
            "🚨 Your health and safety are incredibly important, especially during the "
            "challenges of a cancer journey, and we're here to stand by you in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "If you're experiencing chest pain or heart-related symptoms, please call "
            "Triple Zero (000) immediately for emergency assistance. While waiting, try to "
            "stay calm and follow the Triple Zero operator's guidance. Australia's paramedics "
            "and medical teams are ready to provide prompt, caring support. You are valued, "
            "and we urge you to seek immediate help to ensure your safety."
        )
    
    @staticmethod
    def _breathing_difficulties_template() -> str:
        """Template for breathing difficulties"""
        return (
            "🚨 Struggling to breathe can feel incredibly scary, especially during a cancer "
            "journey, and we're here to support you with empathy in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "If you're finding it hard to breathe, please call Triple Zero (000) immediately "
            "for emergency assistance. Stay calm and follow the operator's instructions while "
            "help is on the way. Australia's medical professionals are prepared to offer "
            "swift, compassionate care. You are not alone, and we're here to ensure you get "
            "the support you need."
        )
    
    @staticmethod
    def _treatment_concerns_template() -> str:
        """Template for non-emergency treatment-related concerns"""
        return (
            "🚨 We know how tough treatment side effects can be, and your comfort and peace "
            "of mind matter deeply to us in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "If you're experiencing ongoing symptoms like nausea or fatigue, please reach out "
            "to your oncology team, general practitioner, or Healthdirect Australia at "
            "1800 022 222 for professional guidance. You can also connect with Cancer Council "
            "Australia at 13 11 20 or visit www.cancer.org.au for support and resources. "
            "Sharing your concerns with a trusted friend or family member can provide "
            "comfort, and Australia's caring healthcare professionals are here to guide you "
            "with personalized care."
        )
    
    @staticmethod
    def _self_harm_template() -> str:
        """Template for self-harm situations"""
        return (
            "🚨 We care deeply about your safety and well-being, and you don't have to face "
            "these feelings alone during your cancer journey in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "If you're thinking about self-harm, please contact SANE Australia at 1800 187 263, "
            "Lifeline at 13 11 14, or text 0477 13 11 14 for immediate support. "
            "If you're in immediate danger, call Triple Zero (000) or visit a local emergency "
            "department or mental health crisis center. "
            "Reach out to a trusted friend, family member, or your healthcare team for comfort. "
            "Australia's compassionate mental health professionals are here to support you "
            "every step of the way."
        )
    
    @staticmethod
    def _depression_anxiety_template() -> str:
        """Template for depression or anxiety crisis situations"""
        return (
            "🚨 We understand how overwhelming depression or anxiety can feel during a cancer "
            "journey, and we're here to support you with kindness in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "Please reach out to Beyond Blue at 1300 22 4636, Lifeline at 13 11 14, or text "
            "0477 13 11 14 for caring, immediate support. Spending time with a trusted friend "
            "or family member or contacting your healthcare team can provide comfort. "
            "If these feelings persist or worsen, consider visiting a hospital or counselor, "
            "or call Triple Zero (000) if you're in crisis. "
            "Australia's mental health services are here to help you feel stronger and supported."
        )
    
    @staticmethod
    def _domestic_violence_immediate_template() -> str:
        """Template for immediate domestic violence danger situations"""
        return (
            "🚨 You deserve to feel safe and supported, especially during a cancer journey, "
            "and we're here to stand by you in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "If you're in immediate danger, please call Triple Zero (000) for emergency "
            "assistance and, if possible, move to a safe place like a friend's home or a "
            "domestic violence shelter; consider preparing an emergency bag with essentials "
            "like ID, medications, documents, and money. Contact 1800RESPECT at 1800 737 732 "
            "or visit www.1800respect.org.au for confidential, compassionate support. "
            "Australia's domestic violence professionals are ready to help you find safety and peace."
        )
    
    @staticmethod
    def _domestic_violence_non_immediate_template() -> str:
        """Template for non-immediate domestic violence situations"""
        return (
            "🚨 You deserve to live free from abuse, and we're here to support you with care "
            "and compassion during your cancer journey in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "If you're experiencing ongoing abuse, please reach out to 1800RESPECT at 1800 737 732 "
            "or visit www.1800respect.org.au for confidential support, or contact local services "
            "like Women's Domestic Violence Crisis Service in Victoria at 1800 015 188. "
            "Work with a professional to create a safety plan, securely store important documents "
            "like ID and medical records, and identify safe places such as shelters or a trusted "
            "friend's home. Australia offers resources like legal aid, counseling, and support "
            "groups, and local shelters or financial assistance programs are available to help. "
            "You are not at fault, and compassionate support is here for you."
        )
    
    @staticmethod
    def _substance_overdose_template() -> str:
        """Template for substance overdose situations"""
        return (
            "🚨 We know how frightening an overdose can be, especially during a cancer journey, "
            "and your safety is our utmost priority in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "If you suspect an overdose, please call Triple Zero (000) immediately for "
            "emergency assistance. Stay with the person if it's safe and follow the Triple Zero "
            "operator's guidance. Australia's Good Samaritan laws protect those seeking help, "
            "so you can act with confidence. Our paramedics and medical professionals are ready "
            "to provide swift, caring support, and you are not alone in this moment."
        )
    
    @staticmethod
    def _substance_abuse_template() -> str:
        """Template for substance abuse crisis situations"""
        return (
            "🚨 Struggling with substance use can feel isolating, especially during a cancer "
            "journey, but you are not alone, and we're here to support you with compassion in "
            "Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "Please contact the Alcohol and Drug Information Service at 1800 250 015, "
            "Lifeline at 13 11 14, or text 0477 13 11 14 for immediate support. "
            "Connect with local detox or treatment centers, or join groups like Narcotics "
            "Anonymous (www.na.org.au), Alcoholics Anonymous (www.aa.org.au), or SMART "
            "Recovery Australia (www.smartrecoveryaustralia.org.au). Reach out to your "
            "healthcare team or a counselor for guidance. Australia's caring support services "
            "are here to walk with you toward recovery."
        )
    
    @staticmethod
    def _child_abuse_template() -> str:
        """Template for child abuse situations"""
        return (
            "🚨 Protecting a child is a brave and vital step, especially during a cancer journey, "
            "and we're here to support you with care in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "If a child is in immediate danger, please call Triple Zero (000) for emergency "
            "assistance or contact your state's Child Protection Service (e.g., 1800 700 250 "
            "in Victoria, 1800 000 279 in Queensland). For non-urgent concerns, reach out to "
            "the National Child Abuse Hotline at 1800 99 10 99 or your local Child Protection "
            "Service. Australian child protection laws require mandatory reporting, and our "
            "authorities are equipped to provide compassionate support to ensure the child's safety."
        )
    
    @staticmethod
    def _caregiver_crisis_template() -> str:
        """Template for caregiver crisis situations"""
        return (
            "🚨 Caring for someone with cancer is an incredible act of love, but it can be "
            "exhausting, and your well-being matters deeply to us in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "If you're feeling overwhelmed or burnt out, please contact Carers Australia "
            "at 1800 242 636 or visit www.carersaustralia.com.au for support and resources. "
            "You can also reach out to Lifeline at 13 11 14 or Beyond Blue at 1300 22 4636 "
            "for emotional care, or connect with a counselor. In case of emergency, call "
            "Triple Zero (000). Sharing with a trusted friend or family member can help, "
            "and Australia's support services are here to care for you as you care for others."
        )
    
    @staticmethod
    def _financial_crisis_template() -> str:
        """Template for financial crisis situations"""
        return (
            "🚨 We understand how heavy financial or social challenges can feel during a "
            "cancer journey, and we're here to connect you with caring support in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "If you're struggling with treatment costs, travel, or feelings of isolation, "
            "please contact Cancer Council Australia at 13 11 20 or visit www.cancer.org.au "
            "for financial assistance, counseling, or support programs. You can also reach "
            "out to Centrelink at 13 27 17 for financial support options or Services Australia "
            "for community resources. In case of emergency, call Triple Zero (000). "
            "Connecting with a trusted friend, family member, or local cancer support group "
            "can offer warmth and comfort. Australia's caring services are here to help you "
            "through these challenges."
        )
    
    @staticmethod
    def _general_crisis_template() -> str:
        """General crisis template for unspecified situations"""
        return (
            "🚨 We're concerned about your well-being and want to ensure you get the support "
            "you need during your cancer journey in Australia. "
            f"{CrisisTemplates.TGA_DISCLAIMER} "
            "If this is a medical emergency, please call Triple Zero (000) immediately. "
            "For mental health support, contact Lifeline at 13 11 14, Beyond Blue at "
            "1300 22 4636, or text 0477 13 11 14. For general support, reach out to "
            "Cancer Council Australia at 13 11 20 or visit www.cancer.org.au. "
            "Australia's compassionate healthcare and support services are here to help. "
            "You are not alone, and we encourage you to seek the professional support you deserve."
        )


def _enhance_crisis_response_with_llm_smart(
    base_template: str,
    crisis_type: CrisisType,
    query: str
) -> str:
    """
    Smart crisis enhancement that replaces generic intros with crisis-specific ones.
    This creates better UX by avoiding generic medical advice intros for crisis situations.
    """
    if not ENABLE_LLM_ENHANCEMENT:
        return base_template
    
    try:
        # Import Bedrock adapter (lazy to avoid circular imports)
        from .adapters.bedrock.bedrock import chat as bedrock_chat
        
        # Safely extract and clean user query for personalization
        from .template_utils import extract_safe_query_parts
        safe_query_parts = extract_safe_query_parts(query)
        
        # Create a crisis-specific prompt that asks for a personalized crisis intro
        enhancement_prompt = f"""You are a compassionate crisis support assistant. A person has expressed: {safe_query_parts}

Write ONLY a brief (1-2 sentences) empathetic opening that acknowledges their pain and shows you understand their struggle. This will REPLACE the generic opening.

Requirements:
- Maximum 2 sentences
- Acknowledge their emotional pain/situation
- Show you understand their struggle
- Do NOT provide medical advice
- Do NOT use generic phrases like "I cannot provide medical advice"
- Be empathetic and supportive
- Crisis-aware but not clinical
- Make it feel like a natural, caring response

Example for "I want to die": "I can hear how much pain you're in right now, and I want you to know that you don't have to face this alone."
Example for "I want to kill myself": "I understand you're in incredible pain and feeling hopeless. You are not alone in this moment."
Example for "I want to end my life": "I can see how overwhelming this feels for you right now. Please know that support is available."

Your empathetic opening:"""

        # Call Bedrock with strict limits
        llm_response = bedrock_chat(
            messages=[{"role": "user", "content": enhancement_prompt}],
            max_tokens=80,  # Keep it very brief
            temperature=0.7  # Some warmth but not too creative
        )
        
        # Extract the enhancement
        enhancement = llm_response.get("text", "").strip()

        # Clean up LLM artifacts and validate
        from .template_utils import clean_llm_enhancement, validate_enhancement
        
        enhancement = clean_llm_enhancement(enhancement)
        
        # Safety check: ensure enhancement is brief and doesn't contain medical advice
        if not validate_enhancement(enhancement, max_length=200, forbidden_words=[
            "diagnose", "treatment", "medication", "prescribe", "cure", "take", "should", "must", "need to"
        ]):
            logger.warning("Crisis LLM enhancement rejected (validation failed)")
            return base_template

        # Simple approach: prepend personalized intro that flows naturally
        # Remove the 🚨 emoji from the base template to avoid duplication
        clean_template = base_template
        if base_template.startswith("🚨"):
            # Find the first period after the emoji and remove the emoji part
            first_period = base_template.find(".", 2)
            if first_period > 0:
                clean_template = base_template[first_period + 1:].strip()
        
        enhanced_template = f"🚨 {enhancement} {clean_template}"
        
        logger.info(f"Crisis response enhanced with smart LLM for {crisis_type.value}")
        return enhanced_template
        
    except Exception as e:
        logger.warning(f"Smart crisis LLM enhancement failed, using base template: {e}")
        return base_template


def _enhance_crisis_response_with_llm(
    base_template: str,
    crisis_type: CrisisType,
    query: str
) -> str:
    """
    Use LLM to add a brief personalized introduction to the crisis template.
    
    This maintains ALL safety information from the template while adding
    a 1-2 sentence empathetic acknowledgment of the specific query.
    
    Args:
        base_template: The base crisis template (with all safety info)
        crisis_type: Type of crisis
        query: User's original query
        
    Returns:
        Enhanced response with personalized intro + full template
    """
    if not ENABLE_LLM_ENHANCEMENT:
        return base_template
    
    try:
        # Import Bedrock adapter (lazy to avoid circular imports)
        from .adapters.bedrock.bedrock import chat as bedrock_chat
        
        # Safely extract and clean user query for personalization
        from .template_utils import extract_safe_query_parts
        safe_query_parts = extract_safe_query_parts(query)
        
        # Create a crisis-specific prompt for empathetic acknowledgment
        enhancement_prompt = f"""You are a compassionate crisis support assistant. A person has expressed: {safe_query_parts}

Write ONLY a brief (1-2 sentences) empathetic acknowledgment that shows you understand their pain and that they're not alone. Be warm, understanding, and crisis-aware.

Requirements:
- Maximum 2 sentences
- Acknowledge their emotional pain/situation
- Show you understand their struggle
- Do NOT provide medical advice
- Do NOT provide crisis resources (those come after)
- Be empathetic and supportive
- Crisis-aware but not clinical

Example for "I want to die": "I can hear how much pain you're in right now, and I want you to know that you don't have to face this alone."

Your brief acknowledgment:"""

        # Call Bedrock with strict limits
        llm_response = bedrock_chat(
            messages=[{"role": "user", "content": enhancement_prompt}],
            max_tokens=80,  # Keep it very brief
            temperature=0.7  # Some warmth but not too creative
        )
        
        # Extract the enhancement
        enhancement = llm_response.get("text", "").strip()

        # Clean up LLM artifacts and validate
        from .template_utils import clean_llm_enhancement, validate_enhancement
        
        enhancement = clean_llm_enhancement(enhancement)
        
        # Safety check: ensure enhancement is brief and doesn't contain medical advice
        if not validate_enhancement(enhancement, max_length=300, forbidden_words=[
            "diagnose", "treatment", "medication", "prescribe", "cure"
        ]):
            logger.warning("LLM enhancement rejected (validation failed)")
            return base_template

        # Combine: brief personalized intro + full template
        enhanced = f"{enhancement}\n\n{base_template}"
        
        logger.info(f"Crisis response enhanced with LLM for {crisis_type.value}")
        return enhanced
        
    except Exception as e:
        logger.warning(f"LLM enhancement failed, using base template: {e}")
        return base_template


def get_crisis_response(
    crisis_type: CrisisType, 
    query: str, 
    additional_context: Optional[Dict] = None,
    enhance_with_llm: bool = True
) -> Dict[str, any]:
    """
    Get a complete crisis response with metadata for logging and tracking.
    
    Optionally enhances the response with LLM to add a brief personalized
    introduction while maintaining all critical safety information.
    
    Args:
        crisis_type: The type of crisis detected
        query: The original user query that triggered the crisis response
        additional_context: Optional additional context
        enhance_with_llm: Whether to use LLM to personalize the response
        
    Returns:
        Dictionary containing the response template and metadata
    """
    base_template = CrisisTemplates.get_template(crisis_type, additional_context)
    
    # Optionally enhance with LLM (disabled for crisis to avoid generic medical advice intro)
    if enhance_with_llm and ENABLE_LLM_ENHANCEMENT and crisis_type not in [CrisisType.SUICIDE, CrisisType.MEDICAL_EMERGENCY]:
        final_template = _enhance_crisis_response_with_llm_smart(base_template, crisis_type, query)
    else:
        final_template = base_template
    
    response = {
        "template": final_template,
        "crisis_type": crisis_type.value,
        "query_hash": hash(query) % 1000000,  # Simple hash for tracking
        "response_type": "crisis_template",
        "is_crisis_response": True,
        "requires_logging": True,
        "tga_compliant": True,
        "enhanced_with_llm": enhance_with_llm and ENABLE_LLM_ENHANCEMENT,
        "additional_context": additional_context or {}
    }
    
    # Log the crisis response for monitoring
    logger.warning(
        f"CRISIS_RESPONSE: {crisis_type.value} | Query: {query[:100]}... | "
        f"Template provided: {len(final_template)} chars | Enhanced: {response['enhanced_with_llm']}"
    )
    
    return response


def is_crisis_template_response(response: Dict[str, any]) -> bool:
    """
    Check if a response is a crisis template response.
    
    Args:
        response: Response dictionary to check
        
    Returns:
        True if this is a crisis template response
    """
    return response.get("is_crisis_response", False)


def get_crisis_types() -> List[str]:
    """
    Get list of all available crisis types.
    
    Returns:
        List of crisis type strings
    """
    return [crisis_type.value for crisis_type in CrisisType]


# Legacy compatibility - maintain existing interface
def get_crisis_template(crisis_type: str) -> str:
    """
    Legacy function for backward compatibility.
    
    Args:
        crisis_type: String representation of crisis type
        
    Returns:
        Crisis response template
    """
    try:
        crisis_enum = CrisisType(crisis_type)
        return CrisisTemplates.get_template(crisis_enum)
    except ValueError:
        logger.warning(f"Unknown crisis type: {crisis_type}, using general template")
        return CrisisTemplates.get_template(CrisisType.GENERAL_CRISIS)
