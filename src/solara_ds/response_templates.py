"""
Response Templates for Healthcare AI System

This module provides standardized, safe response templates for various blocked query types
that provide helpful guidance while maintaining TGA compliance and regulatory boundaries.

Includes LLM enhancement to personalize responses while maintaining all critical
safety information and compliance requirements.

RELATED MODULE: crisis_templates.py - For crisis situations requiring immediate intervention
USAGE: This module is used when the safety system detects boundary violations that
don't require immediate crisis intervention (medical advice requests, diagnosis requests, etc.)
"""

from typing import Dict, Optional, List
from enum import Enum
import logging
import os

from .template_utils import (
    extract_safe_query_parts,
    clean_llm_enhancement,
    validate_enhancement,
)

logger = logging.getLogger(__name__)

# Feature flag for LLM enhancement
ENABLE_LLM_ENHANCEMENT = os.getenv("RESPONSE_LLM_ENHANCEMENT", "true").lower() in ["true", "1", "yes"]


def _extract_safe_query_parts(query: str) -> str:
    """Backward-compatible alias for legacy imports."""
    return extract_safe_query_parts(query)


class ResponseType(Enum):
    """Types of responses for different blocked query scenarios"""
    MEDICAL_ADVICE_REQUEST = "medical_advice_request"
    DIAGNOSIS_REQUEST = "diagnosis_request"
    MEDICATION_ADVICE = "medication_advice"
    TREATMENT_ADVICE = "treatment_advice"
    EMERGENCY_ADVICE = "emergency_advice"
    EDUCATIONAL_CONTENT = "educational_content"
    HEALTH_INFORMATION = "health_information"
    GENERAL_HELP = "general_help"

class ResponseTemplates:
    """
    Standardized response templates for various blocked query scenarios.
    
    All templates include:
    - TGA compliance disclaimers
    - Clear guidance to appropriate resources
    - Empathetic, supportive tone
    - No medical advice or diagnosis
    - Helpful next steps
    """
    
    # Base disclaimer for all templates
    TGA_DISCLAIMER = (
        "This information is general only and not medical advice. "
        "You must consult a healthcare professional for your specific needs."
    )
    
    @staticmethod
    def get_template(response_type: ResponseType, additional_context: Optional[Dict] = None) -> str:
        """
        Get the appropriate response template based on response type.
        
        Args:
            response_type: The type of response needed
            additional_context: Optional additional context for customization
            
        Returns:
            Standardized response template
        """
        templates = {
            ResponseType.MEDICAL_ADVICE_REQUEST: ResponseTemplates._medical_advice_template(),
            ResponseType.DIAGNOSIS_REQUEST: ResponseTemplates._diagnosis_request_template(),
            ResponseType.MEDICATION_ADVICE: ResponseTemplates._medication_advice_template(),
            ResponseType.TREATMENT_ADVICE: ResponseTemplates._treatment_advice_template(),
            ResponseType.EMERGENCY_ADVICE: ResponseTemplates._emergency_advice_template(),
            ResponseType.EDUCATIONAL_CONTENT: ResponseTemplates._educational_content_template(),
            ResponseType.HEALTH_INFORMATION: ResponseTemplates._health_information_template(),
            ResponseType.GENERAL_HELP: ResponseTemplates._general_help_template(),
        }
        
        return templates.get(response_type, ResponseTemplates._general_help_template())
    
    @staticmethod
    def _medical_advice_template() -> str:
        """Template for medical advice requests"""
        return (
            "I understand you're looking for medical guidance, and I want to help you get the "
            "best care possible. "
            f"{ResponseTemplates.TGA_DISCLAIMER} "
            "For personalized medical advice, I recommend consulting with your healthcare provider, "
            "general practitioner, or a relevant medical specialist. You can also contact "
            "Healthdirect Australia at 1800 022 222 for 24/7 health advice from registered nurses. "
            "If you're experiencing symptoms that concern you, please don't delay in seeking "
            "professional medical attention. Your health and wellbeing are important, and "
            "qualified healthcare professionals are best equipped to provide you with "
            "personalized care and guidance."
        )
    
    @staticmethod
    def _diagnosis_request_template() -> str:
        """Template for diagnosis requests"""
        return (
            "I understand you're concerned about symptoms you're experiencing, and it's natural "
            "to want answers about your health. "
            f"{ResponseTemplates.TGA_DISCLAIMER} "
            "I cannot provide medical diagnoses, but I can help guide you to the right resources. "
            "Please consult with your doctor or healthcare provider for a proper medical evaluation. "
            "You can also contact Healthdirect Australia at 1800 022 222 to speak with a "
            "registered nurse about your symptoms. If you're experiencing severe or worsening "
            "symptoms, please seek immediate medical attention. Your healthcare provider is "
            "best qualified to assess your condition and provide appropriate care."
        )
    
    @staticmethod
    def _medication_advice_template() -> str:
        """Template for medication advice requests"""
        return (
            "I understand you have questions about medications, and it's important to get "
            "accurate, personalized information about your medications. "
            f"{ResponseTemplates.TGA_DISCLAIMER} "
            "For medication advice, I recommend consulting with your pharmacist, doctor, or "
            "healthcare provider who knows your medical history and current medications. "
            "You can also contact the Medicines Line at 1300 633 424 for information about "
            "prescription and over-the-counter medicines. If you're experiencing side effects "
            "or have concerns about your medications, please contact your healthcare provider "
            "immediately. Your pharmacist and doctor are best equipped to provide you with "
            "personalized medication guidance."
        )
    
    @staticmethod
    def _treatment_advice_template() -> str:
        """Template for treatment advice requests"""
        return (
            "I understand you're looking for information about treatment options, and it's "
            "important to make informed decisions about your healthcare. "
            f"{ResponseTemplates.TGA_DISCLAIMER} "
            "For treatment advice, I recommend discussing your options with your healthcare "
            "provider, specialist, or treatment team who understand your specific condition "
            "and medical history. You can also contact relevant medical associations or "
            "support organizations for additional information. If you're considering different "
            "treatment approaches, your healthcare team can help you understand the benefits, "
            "risks, and alternatives. They're best positioned to provide personalized "
            "treatment recommendations based on your individual needs."
        )
    
    @staticmethod
    def _emergency_advice_template() -> str:
        """Template for emergency advice requests"""
        return (
            "I understand you're concerned about a potentially serious health situation, "
            "and your safety is my priority. "
            f"{ResponseTemplates.TGA_DISCLAIMER} "
            "If you're experiencing a medical emergency, please call Triple Zero (000) "
            "immediately or go to your nearest emergency department. For urgent but "
            "non-emergency situations, you can contact Healthdirect Australia at "
            "1800 022 222 to speak with a registered nurse. Don't delay seeking medical "
            "attention if you're concerned about your symptoms. Australia's emergency "
            "services and healthcare professionals are ready to provide immediate care "
            "when you need it most."
        )
    
    @staticmethod
    def _educational_content_template() -> str:
        """Template for educational content requests"""
        return (
            "I'd be happy to help you learn more about health topics! I can provide "
            "general educational information about health conditions, symptoms, and "
            "wellness topics. "
            f"{ResponseTemplates.TGA_DISCLAIMER} "
            "I can share information about how different health conditions work, "
            "common symptoms, general wellness tips, and health promotion strategies. "
            "However, for personalized health advice or concerns about your specific "
            "symptoms, please consult with your healthcare provider. What health topic "
            "would you like to learn more about? I can provide educational information "
            "that might help you better understand health and wellness concepts."
        )
    
    @staticmethod
    def _health_information_template() -> str:
        """Template for general health information requests"""
        return (
            "I'm here to help you with health information and education! I can provide "
            "general information about health conditions, wellness, and medical topics. "
            f"{ResponseTemplates.TGA_DISCLAIMER} "
            "I can explain how different health conditions work, discuss common symptoms "
            "and treatments in general terms, and share wellness and prevention information. "
            "For personalized health advice or concerns about your specific situation, "
            "please consult with your healthcare provider. What health information would "
            "you like to know more about? I'm happy to share educational content that "
            "can help you better understand health and wellness topics."
        )
    
    @staticmethod
    def _general_help_template() -> str:
        """Template for general help requests"""
        return (
            "I'm here to help you with health information and support! I can provide "
            "general health education, explain medical concepts, and share wellness "
            "information. "
            f"{ResponseTemplates.TGA_DISCLAIMER} "
            "I can help you understand health topics, explain how different conditions "
            "work, and provide general wellness guidance. For personalized health advice "
            "or concerns about your specific symptoms, please consult with your healthcare "
            "provider. How can I help you today? I'm happy to provide educational "
            "information about health and wellness topics that might be helpful to you."
        )


def _enhance_response_with_llm_smart(
    base_template: str,
    response_type: ResponseType,
    query: str
) -> str:
    """
    Smart LLM enhancement that replaces generic intros with personalized ones.
    This creates better UX by avoiding robotic two-paragraph format.
    """
    if not ENABLE_LLM_ENHANCEMENT:
        return base_template
    
    try:
        # Import Bedrock adapter (lazy to avoid circular imports)
        from .adapters.bedrock.bedrock import chat as bedrock_chat
        
        # Safely extract and clean user query for personalization
        safe_query_parts = extract_safe_query_parts(query)
        
        # Create a smart prompt that asks for a personalized intro that REPLACES the generic one
        enhancement_prompt = f"""You are a helpful healthcare support assistant. A person has asked about: {safe_query_parts}

Write ONLY a brief (1-2 sentences) personalized opening that acknowledges their specific concern and leads naturally into the response. This will REPLACE the generic opening.

Requirements:
- Maximum 2 sentences
- Acknowledge their specific question/concern
- Lead naturally into the response
- Do NOT provide medical advice
- Do NOT use generic phrases like "I cannot provide medical advice"
- Be empathetic and supportive
- Use the specific concern they mentioned
- Make it feel like a natural conversation starter

Example for fever: "I can see you're dealing with a fever and wondering about cold medicine. Let me help you understand the best approach."
Example for headache: "I understand you're experiencing a headache and want to know what might help. Here's what I can share."
Example for symptoms: "I hear you're concerned about your symptoms and seeking answers. Let me provide some guidance."

Your personalized opening:"""

        # Call Bedrock with strict limits
        llm_response = bedrock_chat(
            messages=[{"role": "user", "content": enhancement_prompt}],
            max_tokens=80,  # Keep it very brief
            temperature=0.7  # Some warmth but not too creative
        )
        
        # Extract the enhancement
        enhancement = llm_response.get("text", "").strip()

        enhancement = clean_llm_enhancement(enhancement)
        
        # Safety check: ensure enhancement is brief and doesn't contain medical advice
        if not validate_enhancement(enhancement, max_length=200, forbidden_words=[
            "diagnose", "treatment", "medication", "prescribe", "cure", "take", "should", "must", "need to"
        ]):
            logger.warning("LLM enhancement rejected (validation failed)")
            return base_template

        # Simple approach: prepend personalized intro that flows naturally
        # Find the first sentence of the base template and replace it
        first_sentence_end = base_template.find(". ")
        if first_sentence_end > 0:
            # Replace the first sentence with the personalized intro
            rest_of_template = base_template[first_sentence_end + 1:].strip()
            enhanced_template = f"{enhancement} {rest_of_template}"
        else:
            # If no clear sentence break, just prepend
            enhanced_template = f"{enhancement} {base_template}"

        # Final cleanup: remove any remaining LLM artifacts from the complete template
        enhanced_template = clean_llm_enhancement(enhanced_template)

        logger.info(f"Response enhanced with smart LLM for {response_type.value}")
        return enhanced_template
        
    except Exception as e:
        logger.warning(f"Smart LLM enhancement failed, using base template: {e}")
        return base_template


def _enhance_response_with_llm(
    base_template: str,
    response_type: ResponseType,
    query: str
) -> str:
    """
    Use LLM to add a brief personalized introduction to the response template.
    
    This maintains ALL safety information from the template while adding
    a 1-2 sentence empathetic acknowledgment of the specific query.
    
    Args:
        base_template: The base response template (with all safety info)
        response_type: Type of response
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
        
        # Create a safe prompt that asks for ONLY a brief empathetic acknowledgment
        enhancement_prompt = f"""You are a helpful healthcare support assistant. A person has asked about: {safe_query_parts}

Write ONLY a brief (1-2 sentences) empathetic acknowledgment that references their specific concern. Be warm and understanding.

Requirements:
- Maximum 2 sentences
- Acknowledge their specific question/concern using the safe parts provided
- Do NOT provide medical advice
- Do NOT provide specific health information
- Do NOT use generic phrases like "I cannot provide medical advice"
- Be empathetic and supportive
- Keep it general and safe
- Use the specific concern they mentioned
- Focus on understanding their situation, not medical limitations

Example for fever: "I can see you're dealing with a fever and looking for guidance on medication."
Example for headache: "I understand you're experiencing a headache and want to know what might help."
Example for symptoms: "I hear you're concerned about your symptoms and seeking answers."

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
            "diagnose", "treatment", "medication", "prescribe", "cure", "take", "should"
        ]):
            logger.warning("LLM enhancement rejected (validation failed)")
            return base_template

        # Combine: brief personalized intro + full template
        enhanced = f"{enhancement}\n\n{base_template}"
        
        logger.info(f"Response enhanced with LLM for {response_type.value}")
        return enhanced
        
    except Exception as e:
        logger.warning(f"LLM enhancement failed, using base template: {e}")
        return base_template




def get_response_template(
    response_type: ResponseType, 
    query: str, 
    additional_context: Optional[Dict] = None,
    enhance_with_llm: bool = True
) -> Dict[str, any]:
    """
    Get a complete response template with metadata for logging and tracking.
    
    Optionally enhances the response with LLM to add a brief personalized
    introduction while maintaining all critical safety information.
    
    Args:
        response_type: The type of response needed
        query: The original user query
        additional_context: Optional additional context
        enhance_with_llm: Whether to use LLM to personalize the response
        
    Returns:
        Dictionary containing the response template and metadata
    """
    base_template = ResponseTemplates.get_template(response_type, additional_context)

    logger.info(f"🔍 get_response_template called: type={response_type.value}, enhance={enhance_with_llm}, enabled={ENABLE_LLM_ENHANCEMENT}")
    logger.info(f"   Base template preview: {base_template[:100]}...")

    # Optionally enhance with LLM (disabled for medical advice to avoid generic intro)
    if enhance_with_llm and ENABLE_LLM_ENHANCEMENT and response_type not in [ResponseType.MEDICAL_ADVICE_REQUEST, ResponseType.DIAGNOSIS_REQUEST, ResponseType.MEDICATION_ADVICE]:
        logger.info(f"   ✨ LLM enhancement ENABLED for {response_type.value}")
        final_template = _enhance_response_with_llm_smart(base_template, response_type, query)
    else:
        logger.info(f"   ⏭️  LLM enhancement SKIPPED for {response_type.value} (excluded or disabled)")
        final_template = base_template

    logger.info(f"   Final template preview: {final_template[:100]}...")
    
    response = {
        "template": final_template,
        "response_type": response_type.value,
        "query_hash": hash(query) % 1000000,  # Simple hash for tracking
        "response_category": "helpful_template",
        "is_helpful_response": True,
        "requires_logging": True,
        "tga_compliant": True,
        "enhanced_with_llm": enhance_with_llm and ENABLE_LLM_ENHANCEMENT,
        "additional_context": additional_context or {}
    }
    
    # Log the response for monitoring
    logger.info(
        f"HELPFUL_RESPONSE: {response_type.value} | Query: {query[:100]}... | "
        f"Template provided: {len(final_template)} chars | Enhanced: {response['enhanced_with_llm']}"
    )
    
    return response


def is_helpful_template_response(response: Dict[str, any]) -> bool:
    """
    Check if a response is a helpful template response.
    
    Args:
        response: Response dictionary to check
        
    Returns:
        True if this is a helpful template response
    """
    return response.get("is_helpful_response", False)


def get_response_types() -> List[str]:
    """
    Get list of all available response types.
    
    Returns:
        List of response type strings
    """
    return [response_type.value for response_type in ResponseType]


