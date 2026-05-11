"""
Shared Utilities for Template Systems

This module provides common utilities used by both crisis_templates.py and 
response_templates.py to avoid code duplication and ensure consistency.

Functions:
- _extract_safe_query_parts: Safely extract and clean user query parts for personalization
- _clean_llm_enhancement: Clean up LLM enhancement artifacts
- _validate_enhancement: Validate LLM enhancement for safety
"""

import re
import logging

logger = logging.getLogger(__name__)


def extract_safe_query_parts(query: str) -> str:
    """
    Safely extract and clean parts of the user query for personalization.
    
    This function removes potentially sensitive information while keeping
    general, safe terms that can be used for personalization.
    
    Args:
        query: User's original query
        
    Returns:
        Safe, cleaned query parts for personalization
    """
    if not query:
        return "a health concern"
    
    # Convert to lowercase for processing
    query_lower = query.lower().strip()
    
    # Remove PII and sensitive information
    # Remove names (common patterns)
    query_lower = re.sub(r'\b(?:mr|mrs|ms|dr|prof)\s+\w+', 'someone', query_lower)
    query_lower = re.sub(r'\b[A-Z][a-z]+\s+[A-Z][a-z]+', 'someone', query_lower)
    
    # Remove specific ages
    query_lower = re.sub(r'\b\d{1,2}\s*(?:years?\s*old|yo)\b', 'their age', query_lower)
    
    # Remove specific locations
    query_lower = re.sub(r'\b(?:in|at|near)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\b', 'in their area', query_lower)
    
    # Remove specific dates/times
    query_lower = re.sub(r'\b(?:yesterday|today|tomorrow|last\s+week|next\s+week)\b', 'recently', query_lower)
    query_lower = re.sub(r'\b\d{1,2}:\d{2}\b', 'at a time', query_lower)
    
    # Remove specific numbers that might be sensitive
    query_lower = re.sub(r'\b\d+\b', 'some', query_lower)
    
    # Extract safe health-related terms
    safe_health_terms = []
    
    # Common symptoms (safe to mention)
    symptom_patterns = [
        r'\b(?:headache|head\s+ache|migraine)\b',
        r'\b(?:fever|temperature|hot)\b',
        r'\b(?:cough|coughing)\b',
        r'\b(?:pain|ache|hurts?|sore)\b',
        r'\b(?:tired|fatigue|exhausted)\b',
        r'\b(?:nausea|sick|queasy)\b',
        r'\b(?:dizzy|dizziness|lightheaded)\b',
        r'\b(?:rash|skin\s+problem)\b',
        r'\b(?:stomach\s+ache|abdominal\s+pain)\b',
        r'\b(?:chest\s+pain|heart\s+problem)\b',
        r'\b(?:breathing\s+problem|shortness\s+of\s+breath)\b',
        r'\b(?:sleep\s+problem|insomnia|can\'t\s+sleep)\b',
        r'\b(?:anxiety|worried|stressed)\b',
        r'\b(?:depression|sad|down)\b'
    ]
    
    for pattern in symptom_patterns:
        matches = re.findall(pattern, query_lower)
        safe_health_terms.extend(matches)
    
    # Common health topics (safe to mention)
    topic_patterns = [
        r'\b(?:medication|medicine|drug|pill|tablet)\b',
        r'\b(?:treatment|therapy|cure|healing)\b',
        r'\b(?:diagnosis|diagnose|condition|illness|disease)\b',
        r'\b(?:symptoms|signs|indicators)\b',
        r'\b(?:doctor|physician|healthcare|medical)\b',
        r'\b(?:appointment|visit|consultation)\b',
        r'\b(?:test|testing|examination|checkup)\b',
        r'\b(?:side\s+effects|reactions|allergies)\b',
        r'\b(?:exercise|fitness|workout|physical)\b',
        r'\b(?:diet|nutrition|food|eating)\b',
        r'\b(?:weight|weight\s+loss|weight\s+gain)\b',
        r'\b(?:sleep|rest|insomnia)\b',
        r'\b(?:stress|anxiety|mental\s+health)\b'
    ]
    
    for pattern in topic_patterns:
        matches = re.findall(pattern, query_lower)
        safe_health_terms.extend(matches)
    
    # Remove duplicates and clean up
    safe_health_terms = list(set(safe_health_terms))
    
    # If we found safe health terms, use them
    if safe_health_terms:
        # Take the first few most relevant terms
        relevant_terms = safe_health_terms[:3]
        return f"their {', '.join(relevant_terms)}"
    
    # If no specific health terms, look for general concern indicators
    general_concerns = [
        r'\b(?:what|how|why|when|where)\b',
        r'\b(?:should|need|must|have\s+to)\b',
        r'\b(?:help|advice|guidance|information)\b',
        r'\b(?:concern|worry|question|problem)\b'
    ]
    
    for pattern in general_concerns:
        if re.search(pattern, query_lower):
            return "their health concern"
    
    # Fallback to generic
    return "a health concern"


def clean_llm_enhancement(enhancement: str) -> str:
    """
    Clean up LLM enhancement artifacts.

    Args:
        enhancement: Raw LLM enhancement text

    Returns:
        Cleaned enhancement text
    """
    if not enhancement:
        return ""

    # Remove surrounding quotes
    if enhancement.startswith('"') and enhancement.endswith('"'):
        enhancement = enhancement[1:-1].strip()
    elif enhancement.startswith("'") and enhancement.endswith("'"):
        enhancement = enhancement[1:-1].strip()

    # Remove markdown/common artifacts like [s], [/s], etc.
    enhancement = re.sub(r'\[/?[a-z]\]', '', enhancement).strip()

    # Remove LLM artifacts like "(Topic reference: ...)", "(Topic: ...)", etc.
    enhancement = re.sub(r'\(Topic[^)]*\)\s*', '', enhancement, flags=re.IGNORECASE).strip()

    return enhancement


def validate_enhancement(enhancement: str, max_length: int = 300, 
                        forbidden_words: list = None) -> bool:
    """
    Validate LLM enhancement for safety and appropriateness.
    
    Args:
        enhancement: The enhancement text to validate
        max_length: Maximum allowed length
        forbidden_words: List of words that should not appear
        
    Returns:
        True if enhancement is safe, False otherwise
    """
    if not enhancement:
        return False
    
    # Check length
    if len(enhancement) > max_length:
        logger.warning(f"LLM enhancement rejected (too long: {len(enhancement)} chars)")
        return False
    
    # Check for forbidden words
    if forbidden_words is None:
        forbidden_words = [
            "diagnose", "treatment", "medication", "prescribe", "cure", 
            "take", "should", "must", "need to"
        ]
    
    enhancement_lower = enhancement.lower()
    for word in forbidden_words:
        if word in enhancement_lower:
            logger.warning(f"LLM enhancement rejected (contains forbidden word: {word})")
            return False
    
    return True


def create_enhancement_prompt(query_parts: str, context: str = "healthcare support") -> str:
    """
    Create a standardized enhancement prompt for LLM personalization.
    
    Args:
        query_parts: Safe query parts extracted from user input
        context: Context for the prompt (e.g., "healthcare support", "crisis support")
        
    Returns:
        Formatted enhancement prompt
    """
    return f"""You are a compassionate {context} assistant. A person has expressed concern about: {query_parts}

Write ONLY a brief (1-2 sentences) empathetic acknowledgment that references their specific concern. Be warm and understanding.

Requirements:
- Maximum 2 sentences
- Acknowledge their feelings/situation
- Do NOT provide medical advice
- Do NOT provide specific health information
- Be empathetic and supportive
- Keep it general and safe
- Use the specific concern they mentioned

Your brief acknowledgment:"""
